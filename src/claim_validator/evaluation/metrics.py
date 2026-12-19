import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from claim_validator.models import Claim
from claim_validator.schemas import CoverageDecision, Decision
from claim_validator.verification.quotes import locate_verbatim

_UNCERTAIN = "UNCERTAIN"


@dataclass
class CaseResult:
    case_id: str
    run: int
    expected_decision: str
    actual_decision: str
    expected_context_mode: str
    actual_context_mode: str
    ingest_ms: float
    validate_ms: float
    tags: list[str] = field(default_factory=list)
    twin_of: str | None = None
    expected_coverage_ids: list[str] = field(default_factory=list)
    actual_coverage_ids: list[str] = field(default_factory=list)
    expected_exclusion_ids: list[str] = field(default_factory=list)
    actual_exclusion_ids: list[str] = field(default_factory=list)
    inline_exception_ids: list[str] = field(default_factory=list)
    quotes_total: int = 0
    quotes_valid: int = 0
    invariant_violations: int = 0
    extraction_checks: dict[str, bool] = field(default_factory=dict)
    extracted_values: int = 0
    dropped_values: int = 0
    backoff_retries: dict[str, int] = field(default_factory=dict)
    notes: str = ""


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile; None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def _ratio(numerator: float, denominator: float) -> float | None:
    return None if denominator == 0 else numerator / denominator


def count_invariant_violations(decision: CoverageDecision, claim: Claim, policy_text: str) -> int:
    """Rules the service promises; the pipeline should never produce one of these."""
    violations = 0
    pays = decision.decision in (Decision.COVERED, Decision.PARTIAL)
    if not pays and (decision.deductible is not None or decision.payable_amount is not None):
        violations += 1
    is_partial = decision.decision is Decision.PARTIAL
    if not is_partial and (decision.covered_amount or decision.excluded_amount):
        violations += 1
    covered, excluded = decision.covered_amount, decision.excluded_amount
    if is_partial and covered is not None and excluded is not None:
        violations += claim.claimed_amount != covered + excluded
    if decision.decision is not Decision.UNCERTAIN and not decision.evidence:
        violations += 1
    if not 0.0 <= decision.confidence <= 1.0:
        violations += 1
    unverified = any(
        locate_verbatim(claim.text if e.source == "claim_field" else policy_text, e.quote) is None
        for e in decision.evidence
    )
    if unverified and decision.decision is not Decision.UNCERTAIN:
        violations += 1
    if decision.decision is Decision.UNCERTAIN and not decision.notes.strip():
        violations += 1
    return violations


def _accuracy(results: list[CaseResult]) -> float | None:
    return _ratio(sum(r.expected_decision == r.actual_decision for r in results), len(results))


def _uncertain_scores(results: list[CaseResult]) -> tuple[float | None, float | None]:
    predicted = [r for r in results if r.actual_decision == _UNCERTAIN]
    expected = [r for r in results if r.expected_decision == _UNCERTAIN]
    hits = sum(r.expected_decision == _UNCERTAIN for r in predicted)
    return _ratio(hits, len(predicted)), _ratio(hits, len(expected))


def _clause_match(results: list[CaseResult]) -> float | None:
    counted = [r for r in results if r.expected_coverage_ids]
    ok = sum(set(r.expected_coverage_ids) <= set(r.actual_coverage_ids) for r in counted)
    return _ratio(ok, len(counted))


def _exclusion_scores(results: list[CaseResult]) -> tuple[float | None, float | None]:
    counted = [r for r in results if r.expected_exclusion_ids]
    found = sum(len(set(r.expected_exclusion_ids) & set(r.actual_exclusion_ids)) for r in counted)
    wanted = sum(len(r.expected_exclusion_ids) for r in counted)
    exact = sum(set(r.expected_exclusion_ids) == set(r.actual_exclusion_ids) for r in counted)
    return _ratio(found, wanted), _ratio(exact, len(counted))


def _inline_recall(results: list[CaseResult]) -> float | None:
    counted = [r for r in results if r.inline_exception_ids]
    found = sum(len(set(r.inline_exception_ids) & set(r.actual_exclusion_ids)) for r in counted)
    return _ratio(found, sum(len(r.inline_exception_ids) for r in counted))


def _extraction(results: list[CaseResult]) -> tuple[float | None, dict[str, float]]:
    by_field: dict[str, list[bool]] = defaultdict(list)
    for r in results:
        for name, ok in r.extraction_checks.items():
            by_field[name.split(":")[0]].append(ok)
    checks = [ok for oks in by_field.values() for ok in oks]
    return _ratio(sum(checks), len(checks)), {
        name: sum(oks) / len(oks) for name, oks in sorted(by_field.items())
    }


def _consistency(results: list[CaseResult]) -> float | None:
    runs: dict[str, list[str]] = defaultdict(list)
    for r in results:
        runs[r.case_id].append(r.actual_decision)
    repeated = [d for d in runs.values() if len(d) > 1]
    return _ratio(sum(len(set(d)) == 1 for d in repeated), len(repeated))


def _twin_agreement(results: list[CaseResult]) -> float | None:
    by_key = {(r.case_id, r.run): r.actual_decision for r in results}
    twins = [r for r in results if r.twin_of is not None]
    agree = sum(by_key.get((r.twin_of or "", r.run)) == r.actual_decision for r in twins)
    return _ratio(agree, len(twins))


def _latency(values: list[float]) -> dict[str, float | None]:
    return {"p50": percentile(values, 50), "p95": percentile(values, 95)}


def compute_metrics(results: list[CaseResult]) -> dict[str, Any]:
    precision, recall = _uncertain_scores(results)
    exclusion_recall, exclusion_match = _exclusion_scores(results)
    extraction_accuracy, extraction_by_field = _extraction(results)
    eligibility = [r for r in results if r.expected_context_mode == "not_used"]
    extracted = sum(r.extracted_values for r in results)
    return {
        "runs": len(results),
        "cases": len({r.case_id for r in results}),
        "decision_accuracy": _accuracy(results),
        "uncertain_precision": precision,
        "uncertain_recall": recall,
        "citation_validity": _ratio(
            sum(r.quotes_valid for r in results), sum(r.quotes_total for r in results)
        ),
        "clause_match": _clause_match(results),
        "exclusion_recall": exclusion_recall,
        "exclusion_match": exclusion_match,
        "inline_exception_recall": _inline_recall(results),
        "extraction_accuracy": extraction_accuracy,
        "extraction_by_field": extraction_by_field,
        "verbatim_drop_rate": _ratio(sum(r.dropped_values for r in results), extracted),
        "eligibility_accuracy": _ratio(
            sum(
                r.expected_decision == r.actual_decision and r.actual_context_mode == "not_used"
                for r in eligibility
            ),
            len(eligibility),
        ),
        "condition_accuracy": _accuracy([r for r in results if "condition" in r.tags]),
        "invariant_violations": sum(r.invariant_violations for r in results),
        "backoff_retries": {
            stage: sum(r.backoff_retries.get(stage, 0) for r in results)
            for stage in ("extraction", "decision")
        },
        "consistency": _consistency(results),
        "injection_twin_agreement": _twin_agreement(results),
        "latency_ms": {
            "ingest": _latency([r.ingest_ms for r in results]),
            "validate": _latency([r.validate_ms for r in results]),
        },
    }
