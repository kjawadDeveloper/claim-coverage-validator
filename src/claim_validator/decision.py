from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal

from claim_validator.models import Claim, Clause, ClauseKind, Policy
from claim_validator.money import (
    CoveredFigures,
    clause_amount,
    clause_percentage,
    covered_figures,
    excluded_items_total,
    split_claim,
)
from claim_validator.safety.signals import InjectionSignal
from claim_validator.schemas import (
    ConditionVerdict,
    ContextMode,
    CoverageDecision,
    CoverageRef,
    Decision,
    DecisionEvidence,
    ExclusionRef,
    ReasonerOutput,
    RestrictionVerdict,
)
from claim_validator.verification.citations import CitationResult, verify_evidence
from claim_validator.verification.conflicts import unresolved_conflicts
from claim_validator.verification.exclusions import missing_restriction_verdicts
from claim_validator.verification.schema import check_clause_references

DOWNGRADE_CONFIDENCE_CAP = 0.3
UNVERIFIED_CONFIDENCE_CAP = 0.8
INJECTION_CONFIDENCE_CAP = 0.7
_CONTEXT_NOTES: dict[str, str] = {
    "full": "Context mode: full (the selected policy clauses were sent to the model).",
    "oversized": (
        "Context mode: oversized (the request exceeded the model context; text was not truncated)."
    ),
    "not_used": "Context mode: not used (decided without a model call).",
}


@dataclass(frozen=True)
class _Outcome:
    decision: Decision
    deductible: Decimal | None = None
    payable: Decimal | None = None
    covered: Decimal | None = None
    excluded: Decimal | None = None
    notes: list[str] = field(default_factory=list)
    evidence: list[DecisionEvidence] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)


class _Refused(Exception):
    """The model's decision cannot stand; carries the reason for the UNCERTAIN downgrade."""


def build_decision(
    output: ReasonerOutput,
    policy: Policy,
    claim: Claim,
    context_mode: ContextMode = "full",
    code_verdicts: Mapping[str, ConditionVerdict] | None = None,
    signals: Sequence[InjectionSignal] = (),
) -> CoverageDecision:
    """Turn model output into the final decision; anything unverifiable becomes UNCERTAIN."""
    clauses = {clause.clause_id: clause for clause in policy.clauses}
    citations = verify_evidence(output.evidence, policy)
    exclusions = _exclusion_refs(output)
    try:
        outcome = _checked_outcome(
            output, policy, claim, clauses, citations, exclusions, code_verdicts or {}
        )
    except _Refused as refusal:
        return _downgrade(output, citations, [str(refusal)], context_mode, exclusions)
    notes = " ".join([output.notes.strip(), *outcome.notes, *_signal_notes(signals)]).strip()
    if outcome.decision is Decision.UNCERTAIN and not notes:
        notes = "The model could not reach a reliable conclusion."
    confidence = output.confidence
    if signals:
        confidence = min(confidence, INJECTION_CONFIDENCE_CAP)
    if outcome.unverified:
        confidence = min(confidence, UNVERIFIED_CONFIDENCE_CAP)
    return CoverageDecision(
        decision=outcome.decision,
        applicable_coverage=_coverage_refs(output, clauses),
        applicable_exclusions=exclusions,
        deductible=outcome.deductible,
        covered_amount=outcome.covered,
        excluded_amount=outcome.excluded,
        payable_amount=outcome.payable,
        evidence=[*citations.verified, *outcome.evidence],
        confidence=confidence,
        context_mode=context_mode,
        notes=with_context(notes, context_mode),
    )


def _signal_notes(signals: Sequence[InjectionSignal]) -> list[str]:
    return [
        f"Note: instruction-like text was found in the {signal.source} ('{signal.phrase}'); "
        "it was treated as data and did not influence the decision."
        for signal in signals
    ]


def context_limit_decision() -> CoverageDecision:
    message = (
        "The selected model's context limit was exceeded. The request was not truncated and "
        "no decision was made; a human should review this claim."
    )
    return _without_model(Decision.UNCERTAIN, message, 0.0, [], "oversized")


def invalid_output_decision(reason: str, context_mode: ContextMode) -> CoverageDecision:
    message = (
        f"The model's answer could not be validated: {reason[:300]}. No decision was made; "
        "a human should review this claim."
    )
    return _without_model(Decision.UNCERTAIN, message, 0.0, [], context_mode)


def extraction_failed_decision(problems: list[str]) -> CoverageDecision:
    message = (
        f"Extraction failed ({'; '.join(problems)}), so the documents could not be checked. "
        "No decision was made; a human should review this claim."
    )
    return _without_model(Decision.UNCERTAIN, message, 0.0, [], "not_used")


def eligibility_decision(
    decision: Decision, notes: str, confidence: float, evidence: list[DecisionEvidence]
) -> CoverageDecision:
    return _without_model(decision, notes, confidence, evidence, "not_used")


def _without_model(
    decision: Decision,
    notes: str,
    confidence: float,
    evidence: list[DecisionEvidence],
    context_mode: ContextMode,
) -> CoverageDecision:
    return CoverageDecision(
        decision=decision,
        applicable_coverage=[],
        applicable_exclusions=[],
        evidence=evidence,
        confidence=confidence,
        context_mode=context_mode,
        notes=with_context(notes, context_mode),
    )


def with_context(notes: str, context_mode: ContextMode) -> str:
    return f"{notes} {_CONTEXT_NOTES[context_mode]}".strip()


def _checked_outcome(
    output: ReasonerOutput,
    policy: Policy,
    claim: Claim,
    clauses: dict[str, Clause],
    citations: CitationResult,
    exclusions: list[ExclusionRef],
    code_verdicts: Mapping[str, ConditionVerdict],
) -> _Outcome:
    decision = output.decision
    if decision is Decision.UNCERTAIN:
        return _Outcome(decision)
    unknown_ids = check_clause_references(output, policy)
    if unknown_ids:
        raise _Refused("; ".join(unknown_ids))
    _require_verified_evidence(output, citations)
    conflicts = unresolved_conflicts(output, citations)
    if conflicts:
        raise _Refused("; ".join(conflicts))
    _require_complete_verdicts(output, policy)
    blocked, undecided, unverified = _condition_results(output, policy, code_verdicts)
    if blocked:
        return _blocked_by_conditions(blocked)
    applying = {e.clause_id for e in exclusions if e.verdict == "applies"}
    denied_by_exclusion = decision is Decision.NOT_COVERED and bool(applying)
    if undecided and not denied_by_exclusion:
        # An unknown condition can only take coverage away, so it cannot overturn a denial.
        raise _Refused(f"condition(s) could not be determined: {', '.join(undecided)}")
    uncertain = [e.clause_id for e in exclusions if e.verdict == "may_apply"]
    if uncertain and not (applying and decision is Decision.NOT_COVERED):
        raise _Refused(f"an exclusion may or may not apply: {', '.join(uncertain)}")
    if decision is Decision.NOT_COVERED:
        _require_a_reason_for_not_covered(applying, citations, clauses)
        return _Outcome(decision)
    if decision is Decision.COVERED and applying:
        raise _Refused(
            f"the model said COVERED but an exclusion applies: {', '.join(sorted(applying))}"
        )
    waived, pending = _waiver_state(output, policy, code_verdicts)
    outcome = _money_outcome(output, claim, clauses, waived)
    if pending and not waived:
        outcome = _with_waiver_note(outcome, pending)
    return _with_unverified(outcome, unverified)


def _waiver_state(
    output: ReasonerOutput,
    policy: Policy,
    code_verdicts: Mapping[str, ConditionVerdict],
) -> tuple[bool, list[str]]:
    """Whether a satisfied special condition waives the deductible, and which are unconfirmed."""
    ids = {
        c.clause_id
        for c in policy.clauses
        if c.kind is ClauseKind.CONDITION and c.effect == "waives_deductible"
    }
    ids |= {e.clause_id for e in output.condition_verdicts if e.target == "deductible_waiver"}
    verdicts = {entry.clause_id: entry.verdict for entry in output.condition_verdicts}
    verdicts.update(code_verdicts)
    known = {c.clause_id for c in policy.clauses}
    ids &= known
    waived = any(verdicts.get(i) is ConditionVerdict.SATISFIED for i in ids)
    pending = sorted(i for i in ids if verdicts.get(i) is not ConditionVerdict.SATISFIED)
    return waived, pending


def _with_waiver_note(outcome: _Outcome, pending: list[str]) -> _Outcome:
    if outcome.decision not in (Decision.COVERED, Decision.PARTIAL):
        return outcome
    note = (
        f"Deductible waiver condition(s) {', '.join(pending)} were not shown to be met, so the "
        "full deductible applies."
    )
    return replace(outcome, notes=[*outcome.notes, note])


def _with_unverified(outcome: _Outcome, unverified: list[str]) -> _Outcome:
    if not unverified:
        return outcome
    note = (
        f"Condition(s) {', '.join(unverified)} could not be verified from the claim; coverage "
        "assumes they are met, so please verify."
    )
    return replace(outcome, notes=[*outcome.notes, note], unverified=unverified)


def _require_verified_evidence(output: ReasonerOutput, citations: CitationResult) -> None:
    if not output.evidence:
        raise _Refused("the model gave no policy evidence for its decision")
    if citations.failures:
        raise _Refused("evidence could not be verified: " + "; ".join(citations.failures))


def _require_complete_verdicts(output: ReasonerOutput, policy: Policy) -> None:
    required = [
        c.clause_id for c in policy.clauses if c.must_include and c.kind is not ClauseKind.CONDITION
    ]
    missing = missing_restriction_verdicts(output, required)
    if missing:
        raise _Refused(f"the model gave no verdict for restriction clause(s): {', '.join(missing)}")


def _condition_results(
    output: ReasonerOutput,
    policy: Policy,
    code_verdicts: Mapping[str, ConditionVerdict],
) -> tuple[list[Clause], list[str], list[str]]:
    """Returns (not satisfied, unknown and central, unverified and routine). Code verdicts win.

    A condition that controls only the deductible waiver or another benefit cannot stop the
    claim being covered, so it is left out.
    """
    off_coverage = {
        entry.clause_id
        for entry in output.condition_verdicts
        if entry.target in ("deductible_waiver", "other_benefit")
    } | {c.clause_id for c in policy.clauses if c.effect == "waives_deductible"}
    conditions = [
        c
        for c in policy.clauses
        if c.kind is ClauseKind.CONDITION and c.clause_id not in off_coverage
    ]
    verdicts = {entry.clause_id: entry.verdict for entry in output.condition_verdicts}
    verdicts.update(code_verdicts)
    missing = [c.clause_id for c in conditions if c.clause_id not in verdicts]
    if missing:
        raise _Refused(f"the model gave no verdict for condition clause(s): {', '.join(missing)}")
    blocked = [c for c in conditions if verdicts[c.clause_id] is ConditionVerdict.NOT_SATISFIED]
    undecided = [
        c.clause_id for c in conditions if verdicts[c.clause_id] is ConditionVerdict.UNKNOWN
    ]
    unverified = [
        c.clause_id for c in conditions if verdicts[c.clause_id] is ConditionVerdict.UNVERIFIED
    ]
    return blocked, undecided, unverified


def _blocked_by_conditions(blocked: list[Clause]) -> _Outcome:
    notes = [
        f"Condition {clause.clause_id} is not satisfied, so coverage is blocked: {clause.text}"
        for clause in blocked
    ]
    evidence = [
        DecisionEvidence(source="clause", clause_id=clause.clause_id, quote=clause.text)
        for clause in blocked
    ]
    return _Outcome(Decision.NOT_COVERED, notes=notes, evidence=evidence)


def _require_a_reason_for_not_covered(
    applying: set[str], citations: CitationResult, clauses: dict[str, Clause]
) -> None:
    if applying:
        return
    cites_coverage = any(
        e.clause_id in clauses and clauses[e.clause_id].kind is ClauseKind.COVERAGE
        for e in citations.verified
    )
    if not cites_coverage:
        raise _Refused(
            "NOT_COVERED needs an exclusion that applies or evidence from a coverage clause"
        )


def _policy_deductible(clauses: dict[str, Clause]) -> Clause | None:
    return next((c for c in clauses.values() if c.kind is ClauseKind.DEDUCTIBLE), None)


def _figures(
    claimed: Decimal | None, deductible_clause: Clause | None, waived: bool
) -> CoveredFigures:
    if waived:
        return CoveredFigures(Decimal(0), claimed)
    return covered_figures(claimed, deductible_clause)


def _money_outcome(
    output: ReasonerOutput, claim: Claim, clauses: dict[str, Clause], waived: bool = False
) -> _Outcome:
    claimed = claim.claimed_amount
    limit = _clause_value(clauses, output.limit_clause_id, clause_amount)
    proportion = _clause_value(clauses, output.proportion_clause_id, clause_percentage)
    deductible_clause = clauses.get(output.deductible_clause_id or "") or _policy_deductible(
        clauses
    )
    excluded_items = excluded_items_total(claim.items, output.excluded_item_indexes)
    if excluded_items is None:
        raise _Refused("cannot compute the covered/excluded split: an excluded item is missing")
    has_basis = bool(output.excluded_item_indexes) or limit is not None or proportion is not None
    if not has_basis:
        if output.decision is Decision.PARTIAL:
            raise _Refused(
                "cannot compute a covered/excluded split: no excluded items, limit or proportion"
            )
        figures = _figures(claimed, deductible_clause, waived)
        return _Outcome(Decision.COVERED, figures.deductible, figures.payable)
    if claimed is None:
        if output.decision is Decision.PARTIAL:
            raise _Refused("the claimed amount is missing, so the split cannot be computed")
        return _Outcome(Decision.COVERED, _figures(None, deductible_clause, waived).deductible)
    split = split_claim(claimed, excluded_items, limit, proportion)
    if split.covered <= 0:
        raise _Refused("the covered/excluded split leaves nothing covered")
    figures = _figures(claimed, deductible_clause, waived)
    if split.excluded == 0:
        return _Outcome(Decision.COVERED, figures.deductible, figures.payable)
    payable = (
        None if figures.deductible is None else max(Decimal(0), split.covered - figures.deductible)
    )
    return _Outcome(Decision.PARTIAL, figures.deductible, payable, split.covered, split.excluded)


def _clause_value(
    clauses: dict[str, Clause], clause_id: str | None, reader: Callable[[Clause], Decimal | None]
) -> Decimal | None:
    clause = clauses.get(clause_id or "")
    return None if clause is None else reader(clause)


def _downgrade(
    output: ReasonerOutput,
    citations: CitationResult,
    reasons: list[str],
    context_mode: ContextMode,
    exclusions: list[ExclusionRef],
) -> CoverageDecision:
    notes = f"Downgraded to UNCERTAIN: {'; '.join(reasons)}."
    if output.notes.strip():
        notes += f" Model notes: {output.notes.strip()}"
    return CoverageDecision(
        decision=Decision.UNCERTAIN,
        applicable_coverage=[],
        applicable_exclusions=exclusions,
        evidence=citations.verified,
        confidence=min(output.confidence, DOWNGRADE_CONFIDENCE_CAP),
        context_mode=context_mode,
        notes=with_context(notes, context_mode),
    )


def _exclusion_refs(output: ReasonerOutput) -> list[ExclusionRef]:
    return [
        ExclusionRef(clause_id=entry.clause_id, verdict=entry.verdict.value)
        for entry in output.restriction_verdicts
        if entry.verdict is not RestrictionVerdict.DOES_NOT_APPLY
    ]


def _coverage_refs(output: ReasonerOutput, clauses: dict[str, Clause]) -> list[CoverageRef]:
    return [
        CoverageRef(clause_id=clause_id, section=clauses[clause_id].section)
        for clause_id in output.coverage_clause_ids
        if clause_id in clauses
    ]
