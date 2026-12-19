from decimal import Decimal

from claim_validator.decision import build_decision
from claim_validator.schemas import Decision
from tests.factories import covered_output, ready_claim, ready_policy


def test_covered_decision_cites_verbatim_text_and_computes_money_in_code() -> None:
    decision = build_decision(covered_output(), ready_policy(), ready_claim())

    assert decision.decision is Decision.COVERED
    assert decision.deductible == Decimal("500")
    assert decision.payable_amount == Decimal("3700.00")
    assert [e.clause_id for e in decision.evidence] == ["1.1"]
    assert decision.evidence[0].quote in ready_policy().text
    assert [(c.clause_id, c.section) for c in decision.applicable_coverage] == [
        ("1.1", "Section 1 - Coverage")
    ]
    assert decision.context_mode == "full"
    assert decision.confidence == 0.9


def test_decision_without_evidence_is_downgraded_and_never_confident() -> None:
    decision = build_decision(covered_output(evidence=[]), ready_policy(), ready_claim())

    assert decision.decision is Decision.UNCERTAIN
    assert decision.confidence <= 0.3
    assert decision.deductible is None and decision.payable_amount is None
    assert "evidence" in decision.notes.lower()


def test_unverifiable_quote_downgrades_to_uncertain() -> None:
    bad = covered_output(evidence=[{"clause_id": "1.1", "quote": "We cover everything."}])

    decision = build_decision(bad, ready_policy(), ready_claim())

    assert decision.decision is Decision.UNCERTAIN
    assert decision.evidence == []
    assert "could not be verified" in decision.notes


def test_a_not_covered_decision_carries_no_deductible() -> None:
    output = covered_output(decision="NOT_COVERED")

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.NOT_COVERED
    assert decision.deductible is None and decision.payable_amount is None


def test_confidence_comes_from_the_model_but_stays_bounded() -> None:
    decision = build_decision(covered_output(confidence=1.0), ready_policy(), ready_claim())

    assert 0.0 <= decision.confidence <= 1.0


from claim_validator.models import ClaimItem  # noqa: E402
from tests.conftest import fixture_text  # noqa: E402

FLOOD_QUOTE = "We do not cover loss caused by flood"
LIMIT_QUOTE = "The limit for personal property is $10,000 per claim"


def verdicts(**changes: str) -> list[dict[str, str]]:
    base = {
        "1.1": "does_not_apply",
        "2.1": "does_not_apply",
        "2.2": "does_not_apply",
        "2.3": "does_not_apply",
        "5.1": "does_not_apply",
    }
    base.update(changes)
    return [{"clause_id": k, "verdict": v} for k, v in base.items()]


def partial_claim():  # type: ignore[no-untyped-def]
    items = [
        ClaimItem(index=0, description="Sofa and armchairs", amount=Decimal("3000")),
        ClaimItem(index=1, description="Television", amount=Decimal("9000")),
    ]
    return ready_claim(fixture_text("claim_partial.txt"), amount=Decimal("12000"), items=items)


def test_a_missing_restriction_verdict_makes_the_decision_uncertain() -> None:
    output = covered_output(restriction_verdicts=verdicts()[:-1])

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.UNCERTAIN
    assert "5.1" in decision.notes


def test_may_apply_makes_the_decision_uncertain_and_is_listed_for_review() -> None:
    output = covered_output(restriction_verdicts=verdicts(**{"2.2": "may_apply"}))

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.UNCERTAIN
    assert [(e.clause_id, e.verdict) for e in decision.applicable_exclusions] == [
        ("2.2", "may_apply")
    ]


def test_may_apply_does_not_stop_a_not_covered_decision_when_another_exclusion_applies() -> None:
    output = covered_output(
        decision="NOT_COVERED",
        restriction_verdicts=verdicts(**{"2.1": "applies", "2.2": "may_apply"}),
        evidence=[{"clause_id": "2.1", "quote": FLOOD_QUOTE}],
    )

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.NOT_COVERED
    assert {(e.clause_id, e.verdict) for e in decision.applicable_exclusions} == {
        ("2.1", "applies"),
        ("2.2", "may_apply"),
    }


def test_covered_is_refused_when_an_exclusion_applies() -> None:
    output = covered_output(restriction_verdicts=verdicts(**{"2.1": "applies"}))

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.UNCERTAIN
    assert "applies" in decision.notes


def test_not_covered_names_the_exclusion_and_carries_no_deductible() -> None:
    output = covered_output(
        decision="NOT_COVERED",
        restriction_verdicts=verdicts(**{"2.1": "applies"}),
        evidence=[{"clause_id": "2.1", "quote": FLOOD_QUOTE}],
    )

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.NOT_COVERED
    assert [(e.clause_id, e.verdict) for e in decision.applicable_exclusions] == [
        ("2.1", "applies")
    ]
    assert decision.deductible is None and decision.payable_amount is None
    assert decision.evidence[0].quote.startswith(FLOOD_QUOTE)


def test_not_covered_without_an_exclusion_needs_evidence_from_a_coverage_clause() -> None:
    cited_coverage = covered_output(
        decision="NOT_COVERED",
        evidence=[{"clause_id": "1.1", "quote": "We cover direct physical loss to the dwelling"}],
    )
    cited_other = covered_output(
        decision="NOT_COVERED",
        evidence=[{"clause_id": "4.2", "quote": "The deductible is $500 per claim"}],
    )

    assert build_decision(cited_coverage, ready_policy(), ready_claim()).decision is (
        Decision.NOT_COVERED
    )
    refused = build_decision(cited_other, ready_policy(), ready_claim())
    assert refused.decision is Decision.UNCERTAIN
    assert "coverage" in refused.notes


def test_partial_from_a_limit_states_covered_excluded_and_payable_amounts() -> None:
    output = covered_output(
        decision="PARTIAL",
        coverage_clause_ids=["1.2"],
        limit_clause_id="4.1",
        evidence=[{"clause_id": "4.1", "quote": LIMIT_QUOTE}],
    )

    decision = build_decision(output, ready_policy(), partial_claim())

    assert decision.decision is Decision.PARTIAL
    assert decision.covered_amount == Decimal("10000")
    assert decision.excluded_amount == Decimal("2000")
    assert decision.covered_amount + decision.excluded_amount == Decimal("12000")  # type: ignore[operator]
    assert decision.deductible == Decimal("500")
    assert decision.payable_amount == Decimal("9500")


def test_partial_from_excluded_items_subtracts_their_amounts() -> None:
    output = covered_output(
        decision="PARTIAL",
        restriction_verdicts=verdicts(**{"2.3": "applies"}),
        excluded_item_indexes=[1],
        evidence=[
            {"clause_id": "2.3", "quote": "We do not cover loss to property used for business"}
        ],
    )

    decision = build_decision(output, ready_policy(), partial_claim())

    assert decision.decision is Decision.PARTIAL
    assert (decision.covered_amount, decision.excluded_amount) == (Decimal("3000"), Decimal("9000"))
    assert decision.payable_amount == Decimal("2500")
    assert [(e.clause_id, e.verdict) for e in decision.applicable_exclusions] == [
        ("2.3", "applies")
    ]


def test_partial_without_a_claimed_amount_is_uncertain() -> None:
    output = covered_output(
        decision="PARTIAL",
        limit_clause_id="4.1",
        evidence=[{"clause_id": "4.1", "quote": LIMIT_QUOTE}],
    )

    decision = build_decision(output, ready_policy(), ready_claim(amount=None))

    assert decision.decision is Decision.UNCERTAIN
    assert "claimed amount" in decision.notes
    assert decision.covered_amount is None and decision.excluded_amount is None


def test_partial_with_no_basis_for_a_split_is_uncertain() -> None:
    decision = build_decision(covered_output(decision="PARTIAL"), ready_policy(), partial_claim())

    assert decision.decision is Decision.UNCERTAIN
    assert "split" in decision.notes


def test_excluding_an_item_that_has_no_amount_is_uncertain() -> None:
    output = covered_output(decision="PARTIAL", excluded_item_indexes=[5])

    decision = build_decision(output, ready_policy(), partial_claim())

    assert decision.decision is Decision.UNCERTAIN
    assert "split" in decision.notes


def test_a_covered_decision_over_a_stated_limit_becomes_partial() -> None:
    output = covered_output(limit_clause_id="4.1")

    decision = build_decision(output, ready_policy(), partial_claim())

    assert decision.decision is Decision.PARTIAL
    assert decision.covered_amount == Decimal("10000")


def test_a_partial_decision_that_covers_everything_becomes_covered() -> None:
    output = covered_output(decision="PARTIAL", limit_clause_id="4.1")

    decision = build_decision(output, ready_policy(), ready_claim(amount=Decimal("4200")))

    assert decision.decision is Decision.COVERED
    assert decision.covered_amount is None and decision.excluded_amount is None
    assert decision.payable_amount == Decimal("3700")


def unknown_condition() -> list[dict[str, str]]:
    return [
        {"clause_id": "3.1", "verdict": "satisfied"},
        {"clause_id": "3.2", "verdict": "unknown"},
    ]


def test_an_unknown_condition_cannot_overturn_a_denial_that_rests_on_an_exclusion() -> None:
    output = covered_output(
        decision="NOT_COVERED",
        restriction_verdicts=verdicts(**{"2.1": "applies"}),
        condition_verdicts=unknown_condition(),
        evidence=[{"clause_id": "2.1", "quote": FLOOD_QUOTE}],
    )

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.NOT_COVERED
    assert [(e.clause_id, e.verdict) for e in decision.applicable_exclusions] == [
        ("2.1", "applies")
    ]


def test_an_unknown_condition_still_blocks_covered_and_a_denial_with_no_exclusion() -> None:
    covered = covered_output(condition_verdicts=unknown_condition())
    denied = covered_output(
        decision="NOT_COVERED",
        condition_verdicts=unknown_condition(),
        evidence=[{"clause_id": "1.1", "quote": "We cover direct physical loss to the dwelling"}],
    )

    assert build_decision(covered, ready_policy(), ready_claim()).decision is Decision.UNCERTAIN
    assert build_decision(denied, ready_policy(), ready_claim()).decision is Decision.UNCERTAIN


def unverified_condition() -> list[dict[str, str]]:
    return [
        {"clause_id": "3.1", "verdict": "satisfied"},
        {"clause_id": "3.2", "verdict": "unverified"},
    ]


def test_a_routine_condition_the_claim_is_silent_about_does_not_block_coverage() -> None:
    output = covered_output(condition_verdicts=unverified_condition(), confidence=0.95)

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.COVERED
    assert decision.deductible == Decimal("500")
    assert decision.confidence == 0.8
    assert "could not be verified" in decision.notes and "3.2" in decision.notes


def test_an_unverified_condition_keeps_a_lower_confidence_as_it_was() -> None:
    output = covered_output(condition_verdicts=unverified_condition(), confidence=0.5)

    assert build_decision(output, ready_policy(), ready_claim()).confidence == 0.5


def test_unverified_conditions_do_not_change_a_denial() -> None:
    output = covered_output(
        decision="NOT_COVERED",
        restriction_verdicts=verdicts(**{"2.1": "applies"}),
        condition_verdicts=unverified_condition(),
        evidence=[{"clause_id": "2.1", "quote": FLOOD_QUOTE}],
        confidence=0.95,
    )

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.NOT_COVERED
    assert decision.confidence == 0.95


def test_a_condition_central_to_the_loss_that_is_unknown_still_gives_uncertain() -> None:
    output = covered_output(
        condition_verdicts=unknown_condition(), notes="Unknown: was the water shut off?"
    )

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.UNCERTAIN
    assert "3.2" in decision.notes and "shut off" in decision.notes


def test_a_breach_the_claim_admits_blocks_coverage_with_the_condition_cited() -> None:
    output = covered_output(
        condition_verdicts=[
            {"clause_id": "3.1", "verdict": "satisfied"},
            {"clause_id": "3.2", "verdict": "not_satisfied"},
        ]
    )

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.NOT_COVERED
    assert any("reasonable steps" in e.quote for e in decision.evidence)


def failed_condition_output(target: str):  # type: ignore[no-untyped-def]
    return covered_output(
        condition_verdicts=[
            {"clause_id": "3.1", "verdict": "satisfied"},
            {"clause_id": "3.2", "verdict": "not_satisfied", "target": target},
        ]
    )


def test_a_failed_deductible_waiver_condition_does_not_block_coverage() -> None:
    decision = build_decision(
        failed_condition_output("deductible_waiver"), ready_policy(), ready_claim()
    )

    assert decision.decision is Decision.COVERED
    assert decision.deductible == Decimal("500")


def test_a_failed_coverage_condition_still_blocks_coverage() -> None:
    decision = build_decision(failed_condition_output("coverage"), ready_policy(), ready_claim())

    assert decision.decision is Decision.NOT_COVERED
