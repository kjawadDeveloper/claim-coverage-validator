"""Checks a model's policy sections against the unchanged policy text.

Every value the model returns must be found in the policy, ignoring whitespace differences only.
The stored value is the policy's own slice, never the model's wording. Header values that cannot
be found are dropped and listed; coverage, exclusion and condition text that cannot be found is a
problem the model is asked to fix. The contract sections become the clauses the decision works on.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from claim_validator.eligibility.deadlines import normalize_deadline_unit, parse_deadline_amount
from claim_validator.models import Clause, ClauseKind
from claim_validator.schemas import ExtractedClause, PolicyExtraction, SpecialCondition
from claim_validator.selection.keyword_scan import matches_restriction_keywords
from claim_validator.verification.quotes import locate_verbatim

COVERAGE_CLAUSE_ID = "coverage"
DEDUCTIBLE_CLAUSE_ID = "deductible"


@dataclass
class SectionsResult:
    fields: dict[str, str | None] = field(default_factory=dict)
    clauses: list[Clause] = field(default_factory=list)
    dropped_fields: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def check_policy_sections(text: str, extraction: PolicyExtraction) -> SectionsResult:
    result = SectionsResult()
    _keep_fields(text, extraction, result)
    used: set[str] = set()
    _add_coverage(text, extraction, result, used)
    _add_deductible(result, used)
    _add_listed(text, extraction, result, used)
    if not result.clauses and not result.problems:
        result.problems.append(
            "no coverage, exclusion or special condition text was returned; return the insuring "
            "agreement, the exclusions and the special conditions copied from the policy"
        )
    return result


def _keep_fields(text: str, extraction: PolicyExtraction, result: SectionsResult) -> None:
    wanted = {
        "insurer": extraction.identification.insurer,
        "policy_type": extraction.identification.policy_type,
        "policy_number": extraction.identification.policy_number,
        "coverage_type": extraction.identification.coverage_type,
        "period": extraction.identification.period,
        "holder": extraction.policyholder.name,
        "holder_date_of_birth": extraction.policyholder.date_of_birth,
        "holder_address": extraction.policyholder.address,
        "risk_description": extraction.insured_risk.description,
        "risk_identifier": extraction.insured_risk.identifier,
        "premium": extraction.financial_terms.premium,
        "deductible": extraction.financial_terms.deductible,
    }
    for name, value in wanted.items():
        found = locate_verbatim(text, value) if value and value.strip() else None
        if value and value.strip() and found is None:
            result.dropped_fields.append(name)
        result.fields[name] = found


def _unique(wanted: str, used: set[str]) -> str:
    candidate = wanted
    number = 2
    while candidate in used:
        candidate = f"{wanted}-{number}"
        number += 1
    used.add(candidate)
    return candidate


def _clause(
    clause_id: str,
    kind: ClauseKind,
    body: str,
    effect: str | None = None,
    deadline: tuple[int, str] | None = None,
) -> Clause:
    return Clause(
        clause_id=clause_id,
        kind=kind,
        keyword_flag=matches_restriction_keywords(body),
        effect=effect,
        text=body,
        deadline_amount=None if deadline is None else deadline[0],
        deadline_unit=None if deadline is None else deadline[1],
    )


def _add_coverage(
    text: str, extraction: PolicyExtraction, result: SectionsResult, used: set[str]
) -> None:
    if not extraction.coverage or not extraction.coverage.strip():
        return
    body = locate_verbatim(text, extraction.coverage)
    if body is None:
        result.problems.append("coverage: its text was not found word for word in the policy")
        return
    result.clauses.append(_clause(_unique(COVERAGE_CLAUSE_ID, used), ClauseKind.COVERAGE, body))


def _add_deductible(result: SectionsResult, used: set[str]) -> None:
    deductible = result.fields.get("deductible")
    if deductible:
        result.clauses.append(
            _clause(_unique(DEDUCTIBLE_CLAUSE_ID, used), ClauseKind.DEDUCTIBLE, deductible)
        )


def _add_listed(
    text: str, extraction: PolicyExtraction, result: SectionsResult, used: set[str]
) -> None:
    listed: list[tuple[str, str, ClauseKind, Sequence[ExtractedClause | SpecialCondition]]] = [
        ("exclusion", "E", ClauseKind.EXCLUSION, extraction.exclusions),
        ("special condition", "S", ClauseKind.CONDITION, extraction.special_conditions),
    ]
    for name, prefix, kind, items in listed:
        for position, item in enumerate(items, start=1):
            body = locate_verbatim(text, item.text)
            label = (item.clause_id or "").strip() or f"{prefix}{position}"
            if body is None:
                result.problems.append(
                    f"{name} {label!r}: its text was not found word for word in the policy"
                )
                continue
            effect = getattr(item, "effect", None)
            clause_id = _unique(label, used)
            deadline = _checked_deadline(item, body)
            if isinstance(item, SpecialCondition) and item.deadline and deadline is None:
                result.dropped_fields.append(f"deadline of {clause_id}")
            result.clauses.append(_clause(clause_id, kind, body, effect, deadline))


def _checked_deadline(item: object, body: str) -> tuple[int, str] | None:
    """The stated time limit, kept only when it is written in the condition and parses."""
    stated = item.deadline if isinstance(item, SpecialCondition) else None
    if stated is None:
        return None
    lowered = body.lower()
    if stated.amount.lower() not in lowered or stated.unit.lower() not in lowered:
        return None
    amount = parse_deadline_amount(stated.amount)
    unit = normalize_deadline_unit(stated.unit)
    return None if amount is None or unit is None else (amount, unit)
