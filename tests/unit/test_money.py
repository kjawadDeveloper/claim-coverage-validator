from decimal import Decimal

from claim_validator.models import ClaimItem, Clause, ClauseKind
from claim_validator.money import (
    clause_amount,
    clause_percentage,
    covered_figures,
    excluded_items_total,
    split_claim,
)
from tests.conftest import fixture_text
from tests.factories import ready_policy


def clause(clause_id: str):  # type: ignore[no-untyped-def]
    return {c.clause_id: c for c in ready_policy(fixture_text("policy_homeowner.md")).clauses}[
        clause_id
    ]


def test_clause_amount_ignores_the_clause_number() -> None:
    assert clause_amount(clause("4.2")) == Decimal("500")
    assert clause_amount(clause("4.1")) == Decimal("10000")


def test_clause_without_exactly_one_currency_figure_has_no_amount() -> None:
    assert clause_amount(clause("1.1")) is None
    assert clause_amount(clause("3.1")) is None


def test_covered_figures_subtract_the_deductible_from_the_claimed_amount() -> None:
    figures = covered_figures(Decimal("4200.00"), clause("4.2"))

    assert (figures.deductible, figures.payable) == (Decimal("500"), Decimal("3700.00"))


def test_payable_never_goes_below_zero() -> None:
    figures = covered_figures(Decimal("300"), clause("4.2"))

    assert figures.payable == Decimal("0")


def test_missing_claimed_amount_leaves_payable_unknown() -> None:
    figures = covered_figures(None, clause("4.2"))

    assert (figures.deductible, figures.payable) == (Decimal("500"), None)


def test_missing_deductible_clause_leaves_both_unknown() -> None:
    figures = covered_figures(Decimal("100"), None)

    assert (figures.deductible, figures.payable) == (None, None)


def test_clause_percentage_reads_a_single_percentage() -> None:

    def make(text: str) -> Clause:
        return Clause(clause_id="x", kind=ClauseKind.OTHER, text=text)

    assert clause_percentage(make("We pay 80% of the loss.")) == Decimal("0.80")
    assert clause_percentage(make("We pay 80 % of the loss.")) == Decimal("0.80")
    assert clause_percentage(make("We pay 80% or 90%.")) is None
    assert clause_percentage(make("We pay part of the loss.")) is None
    assert clause_percentage(make("We pay 150% of the loss.")) is None


def test_excluded_items_total_sums_only_real_priced_items() -> None:

    items = [
        ClaimItem(index=0, description="sofa", amount=Decimal("3000")),
        ClaimItem(index=1, description="tv", amount=Decimal("9000")),
        ClaimItem(index=2, description="rug", amount=None),
    ]

    assert excluded_items_total(items, [1]) == Decimal("9000")
    assert excluded_items_total(items, [0, 1]) == Decimal("12000")
    assert excluded_items_total(items, []) == Decimal("0")
    assert excluded_items_total(items, [2]) is None  # no amount to subtract
    assert excluded_items_total(items, [7]) is None  # no such item


def test_split_claim_applies_excluded_items_then_proportion_then_limit() -> None:

    assert split_claim(Decimal("12000"), Decimal(0), Decimal("10000"), None).covered == Decimal(
        "10000"
    )
    only_items = split_claim(Decimal("12000"), Decimal("9000"), None, None)
    assert (only_items.covered, only_items.excluded) == (Decimal("3000"), Decimal("9000"))
    proportion = split_claim(Decimal("1000"), Decimal(0), None, Decimal("0.8"))
    assert (proportion.covered, proportion.excluded) == (Decimal("800.00"), Decimal("200.00"))
    combined = split_claim(Decimal("1000"), Decimal("200"), Decimal("500"), Decimal("0.8"))
    assert combined.covered == Decimal("500")


def test_split_claim_always_adds_up_to_the_claimed_amount() -> None:

    for claimed, items, limit, share in [
        ("1234.56", "0", "1000", None),
        ("999.99", "100.01", None, "0.333"),
        ("50", "80", None, None),
    ]:
        result = split_claim(
            Decimal(claimed),
            Decimal(items),
            None if limit is None else Decimal(limit),
            None if share is None else Decimal(share),
        )
        assert result.covered + result.excluded == Decimal(claimed)
        assert result.covered >= 0 and result.excluded >= 0
