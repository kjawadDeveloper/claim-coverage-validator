from claim_validator.schemas import ReasonerOutput
from claim_validator.verification.citations import CitationResult


def unresolved_conflicts(output: ReasonerOutput, citations: CitationResult) -> list[str]:
    """Conflicting clauses need a precedence rule the model has quoted word for word."""
    quoted = {item.clause_id for item in citations.verified}
    problems: list[str] = []
    for conflict in output.conflicts:
        clauses = ", ".join(conflict.clause_ids)
        precedence = conflict.precedence_clause_id
        if precedence is None:
            problems.append(f"clauses {clauses} conflict and no precedence is stated")
        elif precedence not in quoted:
            problems.append(
                f"clauses {clauses} conflict and the precedence in clause {precedence} "
                "is not quoted from the policy"
            )
    return problems
