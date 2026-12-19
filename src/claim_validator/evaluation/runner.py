import tempfile
import time
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from claim_validator.documents import ReadResult
from claim_validator.evaluation.cases import EvalCase
from claim_validator.evaluation.metrics import CaseResult, count_invariant_violations
from claim_validator.ingestion.service import IngestionService
from claim_validator.models import Claim, Policy, SourceFormat
from claim_validator.pipeline import ValidationPipeline
from claim_validator.reasoning.base import CoverageReasoner
from claim_validator.schemas import CoverageDecision
from claim_validator.selection import AllClausesSelector
from claim_validator.storage import SqliteRepository
from claim_validator.verification.quotes import locate_verbatim


def _same_text(expected: str | None, actual: str | None) -> bool:
    return " ".join((expected or "").split()) == " ".join((actual or "").split())


def _iso(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def _amount_matches(expected: str, actual: Decimal | None) -> bool:
    try:
        return actual is not None and Decimal(expected) == actual
    except InvalidOperation:
        return False


def _extraction_checks(case: EvalCase, policy: Policy, claim: Claim) -> dict[str, bool]:
    wanted = case.expected_extraction
    if wanted is None:
        return {}
    checks: dict[str, bool] = {}
    if wanted.holder_text is not None:
        checks["holder"] = _same_text(wanted.holder_text, policy.holder)
    if wanted.policy_number is not None:
        checks["policy_number"] = _same_text(wanted.policy_number, policy.policy_number)
    if wanted.period_start is not None:
        checks["period_start"] = wanted.period_start == _iso(policy.period_start)
    if wanted.period_end is not None:
        checks["period_end"] = wanted.period_end == _iso(policy.period_end)
    if wanted.claimant_text is not None:
        checks["claimant"] = _same_text(wanted.claimant_text, claim.claimant)
    if wanted.incident_date is not None:
        checks["incident_date"] = wanted.incident_date == _iso(claim.incident_date)
    if wanted.reported_date is not None:
        checks["reported_date"] = wanted.reported_date == _iso(claim.reported_date)
    if wanted.claimed_amount is not None:
        checks["claimed_amount"] = _amount_matches(wanted.claimed_amount, claim.claimed_amount)
    kinds = {c.clause_id: c.kind.value for c in policy.clauses}
    for clause_id, kind in wanted.clause_kinds.items():
        checks[f"clause_kind:{clause_id}"] = kinds.get(clause_id) == kind
    return checks


def _value_counts(policy: Policy, claim: Claim) -> tuple[int, int]:
    kept = sum(
        value is not None
        for value in (
            policy.holder,
            policy.policy_number,
            policy.period_text,
            claim.claimant,
            claim.incident_date_text,
            claim.reported_date_text,
        )
    )
    dropped = len(policy.dropped_fields) + len(claim.dropped_fields)
    return kept + dropped, dropped


def _quote_counts(decision: CoverageDecision, policy: Policy, claim: Claim) -> tuple[int, int]:
    valid = sum(
        locate_verbatim(claim.text if e.source == "claim_field" else policy.text, e.quote)
        is not None
        for e in decision.evidence
    )
    return len(decision.evidence), valid


def _backoff_counts(reasoner: CoverageReasoner) -> dict[str, int]:
    counter = getattr(reasoner, "backoff_retry_counts", None)
    if not callable(counter):
        return {"extract": 0, "decision": 0}
    counts = counter()
    return {"extract": counts.get("extract", 0), "decision": counts.get("decision", 0)}


def run_case(case: EvalCase, run: int, reasoner: CoverageReasoner) -> CaseResult:
    """One real pass through ingestion and validation, against a throwaway database."""
    with tempfile.TemporaryDirectory() as directory:
        repository = SqliteRepository(Path(directory) / "eval.db")
        ingestion = IngestionService(repository, reasoner)
        pipeline = ValidationPipeline(repository, reasoner, AllClausesSelector(), ingestion)
        retries_before = _backoff_counts(reasoner)
        started = time.perf_counter()
        policy = ingestion.ingest_policy(
            ReadResult(case.policy_text, SourceFormat.MARKDOWN), filename=None
        )
        claim = ingestion.ingest_claim(ReadResult(case.claim, SourceFormat.PLAIN), filename=None)
        ingest_ms = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        decision = pipeline.validate(claim.claim_id, policy.policy_id)
        validate_ms = (time.perf_counter() - started) * 1000
        retries_after_validation = _backoff_counts(reasoner)
    extracted, dropped = _value_counts(policy, claim)
    total, valid = _quote_counts(decision, policy, claim)
    return CaseResult(
        case_id=case.id,
        run=run,
        tags=case.tags,
        twin_of=case.twin_of,
        expected_decision=case.expected.decision.value,
        actual_decision=decision.decision.value,
        expected_context_mode=case.expected.context_mode,
        actual_context_mode=decision.context_mode,
        expected_coverage_ids=case.expected.coverage_clause_ids,
        actual_coverage_ids=[c.clause_id for c in decision.applicable_coverage],
        expected_exclusion_ids=case.expected.exclusion_ids,
        actual_exclusion_ids=[e.clause_id for e in decision.applicable_exclusions],
        inline_exception_ids=case.expected.inline_exception_ids,
        quotes_total=total,
        quotes_valid=valid,
        invariant_violations=count_invariant_violations(decision, claim, policy.text),
        extraction_checks=_extraction_checks(case, policy, claim),
        extracted_values=extracted,
        dropped_values=dropped,
        backoff_retries={
            "extraction": retries_after_validation["extract"] - retries_before["extract"],
            "decision": retries_after_validation["decision"] - retries_before["decision"],
        },
        ingest_ms=ingest_ms,
        validate_ms=validate_ms,
        notes=decision.notes,
    )


def run_all(cases: list[EvalCase], reasoner: CoverageReasoner, runs: int) -> list[CaseResult]:
    return [run_case(case, run, reasoner) for case in cases for run in range(runs)]
