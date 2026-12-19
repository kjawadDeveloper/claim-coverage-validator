from collections.abc import Mapping
from typing import Literal

from claim_validator.decision import (
    build_decision,
    context_limit_decision,
    extraction_failed_decision,
    invalid_output_decision,
)
from claim_validator.eligibility.checks import check_eligibility
from claim_validator.eligibility.deadlines import code_condition_verdicts
from claim_validator.ingestion.service import IngestionService
from claim_validator.logging_setup import document_debug_context, document_debug_event
from claim_validator.models import Claim, ClauseKind, ExtractionStatus, Policy
from claim_validator.reasoning.base import (
    CoverageReasoner,
    InvalidModelOutputError,
    ModelContextLimitError,
)
from claim_validator.safety.signals import collect_signals
from claim_validator.schemas import (
    ConditionVerdict,
    CoverageDecision,
    InputClause,
    InputItem,
    ReasonerInput,
)
from claim_validator.selection import AllClausesSelector, ClauseSelector, SelectionResult
from claim_validator.storage import Repository
from claim_validator.verification.elements import apply_element_check


class RecordNotFoundError(Exception):
    def __init__(self, kind: Literal["claim", "policy"], record_id: str) -> None:
        super().__init__(f"No {kind} with id {record_id!r}.")
        self.kind = kind
        self.record_id = record_id


def build_reasoner_input(
    policy: Policy,
    claim: Claim,
    selection: SelectionResult,
    code_verdicts: Mapping[str, ConditionVerdict] | None = None,
) -> ReasonerInput:
    clauses = selection.clauses
    return ReasonerInput(
        claimant_statement=claim.claimant_statement,
        claim_items=[InputItem(index=i.index, description=i.description) for i in claim.items],
        claimant=claim.claimant,
        incident_date_text=claim.incident_date_text,
        incident_type=claim.incident_type,
        narrative=claim.narrative,
        third_party=claim.third_party,
        police_report=claim.police_report,
        alcohol_substances=claim.alcohol_substances,
        clauses=[
            InputClause(clause_id=c.clause_id, kind=c.kind, effect=c.effect, text=c.text)
            for c in clauses
        ],
        restriction_ids=[
            c.clause_id for c in clauses if c.must_include and c.kind is not ClauseKind.CONDITION
        ],
        condition_ids=[c.clause_id for c in clauses if c.kind is ClauseKind.CONDITION],
        code_condition_verdicts=dict(code_verdicts or {}),
    )


class ValidationPipeline:
    """A fixed sequence of steps; only the model calls are agentic, and each is a single call.

    Load (404 first), make sure both documents are extracted, run the code-only eligibility
    checks, select the clauses that belong to the claim, make one judgment call over those
    clauses, then verify the result in code and work out the deductible and payable amounts.
    """

    def __init__(
        self,
        repository: Repository,
        reasoner: CoverageReasoner,
        selector: ClauseSelector | None = None,
        ingestion: IngestionService | None = None,
        debug_documents: bool = False,
    ) -> None:
        self._repository = repository
        self._reasoner = reasoner
        self._selector = selector or AllClausesSelector()
        self._ingestion = ingestion or IngestionService(repository, reasoner)
        self._debug_documents = debug_documents

    def validate(self, claim_id: str, policy_id: str) -> CoverageDecision:
        with document_debug_context(self._debug_documents, "validation", claim_id):
            document_debug_event("validation_started", claim_id=claim_id, policy_id=policy_id)
            decision = self._validate(claim_id, policy_id)
            document_debug_event("validation_returned", data=decision.model_dump(mode="json"))
            return decision

    def _validate(self, claim_id: str, policy_id: str) -> CoverageDecision:
        claim = self._repository.get_claim(claim_id)
        if claim is None:
            raise RecordNotFoundError("claim", claim_id)
        policy = self._repository.get_policy(policy_id)
        if policy is None:
            raise RecordNotFoundError("policy", policy_id)
        try:
            policy = self._ingestion.ensure_policy_extracted(policy)
            claim = self._ingestion.ensure_claim_extracted(claim)
        except ModelContextLimitError:
            return context_limit_decision()
        failed = _failed_extractions(policy, claim)
        if failed:
            return extraction_failed_decision(failed)
        document_debug_event(
            "policy_clauses",
            data=[
                {"clause_id": c.clause_id, "kind": c.kind.value, "text": c.text}
                for c in policy.clauses
            ],
        )
        early = check_eligibility(policy, claim)
        if early is not None:
            document_debug_event("eligibility_decided", data=early.model_dump(mode="json"))
            return early
        code_verdicts = code_condition_verdicts(policy, claim)
        document_debug_event(
            "code_condition_verdicts", data={k: v.value for k, v in code_verdicts.items()}
        )
        selection = self._selector.select(policy, claim)
        try:
            chosen_ids = self._reasoner.select_clauses(policy, claim)
            document_debug_event("clauses_selected", clause_ids=chosen_ids)
            subset = [c for c in policy.clauses if c.clause_id in set(chosen_ids)]
            subset_policy = policy.model_copy(update={"clauses": subset})
            request = build_reasoner_input(
                subset_policy, claim, SelectionResult(subset, selection.mode), code_verdicts
            )
            document_debug_event(
                "reasoner_input",
                mode=selection.mode,
                restriction_ids=request.restriction_ids,
                condition_ids=request.condition_ids,
                clause_ids=[c.clause_id for c in request.clauses],
            )
            output = self._reasoner.judge(request)
            document_debug_event("judge_returned", data=output.model_dump(mode="json"))
            checked = apply_element_check(output)
            if checked is not output:
                document_debug_event("element_check_applied", data=checked.model_dump(mode="json"))
                output = checked
        except ModelContextLimitError:
            document_debug_event("reasoning_failed", reason="model context limit exceeded")
            return context_limit_decision()
        except InvalidModelOutputError as error:
            document_debug_event("reasoning_failed", reason=str(error))
            return invalid_output_decision(str(error), selection.mode)
        signals = collect_signals(claim.text, policy.text)
        document_debug_event("injection_signals", count=len(signals))
        return build_decision(output, subset_policy, claim, selection.mode, code_verdicts, signals)


def _failed_extractions(policy: Policy, claim: Claim) -> list[str]:
    problems: list[str] = []
    if policy.extraction_status is ExtractionStatus.FAILED:
        problems.append(f"policy: {policy.extraction_error}")
    if claim.extraction_status is ExtractionStatus.FAILED:
        problems.append(f"claim: {claim.extraction_error}")
    return problems
