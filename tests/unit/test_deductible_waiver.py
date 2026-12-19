from decimal import Decimal

from claim_validator.decision import build_decision
from claim_validator.models import Policy
from claim_validator.schemas import Decision
from tests.factories import covered_output, ready_claim, ready_policy


def waiver_policy() -> Policy:
    policy = ready_policy()
    clauses = [
        c.model_copy(update={"effect": "waives_deductible"}) if c.clause_id == "3.2" else c
        for c in policy.clauses
    ]
    return policy.model_copy(update={"clauses": clauses})


def output_with(verdict: str, **changes: object):  # type: ignore[no-untyped-def]
    return covered_output(
        condition_verdicts=[
            {"clause_id": "3.1", "verdict": "satisfied"},
            {"clause_id": "3.2", "verdict": verdict},
        ],
        **changes,
    )


def test_a_model_that_names_no_deductible_clause_gets_the_policys_deductible() -> None:
    decision = build_decision(
        covered_output(deductible_clause_id=None), ready_policy(), ready_claim()
    )

    assert decision.decision is Decision.COVERED
    assert decision.deductible == Decimal("500")
    assert decision.payable_amount == Decimal("3700.00")


def test_a_satisfied_waiver_condition_sets_the_deductible_to_zero() -> None:
    decision = build_decision(output_with("satisfied"), waiver_policy(), ready_claim())

    assert decision.decision is Decision.COVERED
    assert decision.deductible == Decimal("0")
    assert decision.payable_amount == Decimal("4200.00")
    assert "waiver" not in decision.notes.lower()


def test_a_model_target_of_deductible_waiver_also_waives_the_deductible() -> None:
    output = covered_output(
        condition_verdicts=[
            {"clause_id": "3.1", "verdict": "satisfied"},
            {"clause_id": "3.2", "verdict": "satisfied", "target": "deductible_waiver"},
        ]
    )

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.deductible == Decimal("0")
    assert decision.payable_amount == Decimal("4200.00")


def test_an_unmet_or_unknown_waiver_keeps_the_full_deductible_and_says_so() -> None:
    for verdict in ("not_satisfied", "unknown"):
        decision = build_decision(output_with(verdict), waiver_policy(), ready_claim())

        assert decision.decision is Decision.COVERED
        assert decision.deductible == Decimal("500")
        assert decision.payable_amount == Decimal("3700.00")
        assert (
            "Deductible waiver condition(s) 3.2 were not shown to be met, so the full "
            "deductible applies."
        ) in decision.notes


def test_a_failed_waiver_condition_does_not_block_coverage() -> None:
    decision = build_decision(output_with("not_satisfied"), waiver_policy(), ready_claim())

    assert decision.decision is Decision.COVERED
