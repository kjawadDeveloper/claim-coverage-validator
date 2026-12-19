from claim_validator.models import ClauseKind
from claim_validator.pipeline import build_reasoner_input
from claim_validator.selection import AllClausesSelector
from tests.factories import ready_claim, ready_policy


def test_restriction_ids_are_the_union_of_classified_and_keyword_flagged_clauses() -> None:
    policy = ready_policy()
    claim = ready_claim()

    request = build_reasoner_input(policy, claim, AllClausesSelector().select(policy, claim))

    # 2.x are exclusions, 5.1 an endorsement, 1.1 is a coverage clause caught only by "unless".
    assert request.restriction_ids == ["1.1", "2.1", "2.2", "2.3", "5.1"]
    assert request.condition_ids == ["3.1", "3.2"]
    assert next(c for c in policy.clauses if c.clause_id == "1.1").kind is ClauseKind.COVERAGE


def test_a_clause_the_model_classes_as_an_exclusion_is_always_included() -> None:
    policy = ready_policy()
    reclassified = [
        c.model_copy(update={"kind": ClauseKind.EXCLUSION}) if c.clause_id == "6.1" else c
        for c in policy.clauses
    ]
    policy = policy.model_copy(update={"clauses": reclassified})
    claim = ready_claim()

    request = build_reasoner_input(policy, claim, AllClausesSelector().select(policy, claim))

    assert "6.1" in request.restriction_ids
