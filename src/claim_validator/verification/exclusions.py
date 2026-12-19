from collections.abc import Sequence

from claim_validator.schemas import ReasonerOutput


def missing_restriction_verdicts(output: ReasonerOutput, required_ids: Sequence[str]) -> list[str]:
    """Required clause ids the model gave no verdict for, in the order they were required."""
    given = {entry.clause_id for entry in output.restriction_verdicts}
    return [clause_id for clause_id in required_ids if clause_id not in given]
