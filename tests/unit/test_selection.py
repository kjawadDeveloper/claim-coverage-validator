from claim_validator.selection import AllClausesSelector
from tests.factories import ready_claim, ready_policy


def test_all_clauses_selector_returns_every_clause_in_full_mode() -> None:
    policy = ready_policy()

    result = AllClausesSelector().select(policy, ready_claim())

    assert result.mode == "full"
    assert [c.clause_id for c in result.clauses] == [c.clause_id for c in policy.clauses]
