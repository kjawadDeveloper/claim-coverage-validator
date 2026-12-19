from collections.abc import Iterator

from claim_validator.models import Policy
from claim_validator.schemas import ReasonerOutput


def _referenced_ids(output: ReasonerOutput) -> Iterator[tuple[str, str]]:
    for clause_id in output.coverage_clause_ids:
        yield "coverage_clause_ids", clause_id
    for restriction in output.restriction_verdicts:
        yield "restriction_verdicts", restriction.clause_id
    for condition in output.condition_verdicts:
        yield "condition_verdicts", condition.clause_id
    for conflict in output.conflicts:
        for clause_id in conflict.clause_ids:
            yield "conflicts", clause_id
        if conflict.precedence_clause_id is not None:
            yield "conflicts.precedence_clause_id", conflict.precedence_clause_id
    for name in ("limit_clause_id", "deductible_clause_id", "proportion_clause_id"):
        clause_id = getattr(output, name)
        if clause_id is not None:
            yield name, clause_id
    for evidence in output.evidence:
        yield "evidence", evidence.clause_id


def check_clause_references(output: ReasonerOutput, policy: Policy) -> list[str]:
    """Every clause id the model mentions must exist in the policy; list the ones that do not."""
    known = {clause.clause_id for clause in policy.clauses}
    return [
        f"{where} refers to unknown clause {clause_id!r}"
        for where, clause_id in _referenced_ids(output)
        if clause_id not in known
    ]
