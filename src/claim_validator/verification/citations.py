from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from claim_validator.models import Policy
from claim_validator.schemas import DecisionEvidence, Evidence
from claim_validator.verification.quotes import locate_verbatim


@dataclass
class CitationResult:
    verified: list[DecisionEvidence] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)


def verify_evidence(evidence: Sequence[Evidence], policy: Policy) -> CitationResult:
    """Keep only quotes found inside the clause they cite, returning the policy's own text."""
    clauses = {clause.clause_id: clause for clause in policy.clauses}
    result = CitationResult()
    for item in evidence:
        clause = clauses.get(item.clause_id)
        if clause is None:
            result.failures.append(f"unknown clause {item.clause_id!r}")
            continue
        found = locate_verbatim(clause.text, item.quote)
        if found is None:
            result.failures.append(f"quote not found in clause {item.clause_id}")
            continue
        result.verified.append(
            DecisionEvidence(source="clause", clause_id=item.clause_id, quote=found)
        )
    return result


def field_evidence(
    source: Literal["policy_field", "claim_field"], field_name: str, value: str, text: str
) -> DecisionEvidence | None:
    found = locate_verbatim(text, value)
    if found is None:
        return None
    return DecisionEvidence(source=source, field=field_name, quote=found)
