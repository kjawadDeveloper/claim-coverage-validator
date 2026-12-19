from decimal import Decimal

import pytest

from claim_validator.ingestion.claim_amount import (
    determine_claimed_amount,
    parse_items,
    parse_money,
    reconcile_extracted_amount,
)
from claim_validator.models import AmountSource
from tests.conftest import fixture_text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("$4,200.00", Decimal("4200.00")),
        ("USD 4200", Decimal("4200")),
        ("1,250.5", Decimal("1250.5")),
        ("about $300 total", Decimal("300")),
    ],
)
def test_money_is_normalized_to_decimal(text: str, expected: Decimal) -> None:
    assert parse_money(text) == expected


@pytest.mark.parametrize("text", ["", "a lot", "$100 or $200", "$1.5k"])
def test_unclear_money_is_none(text: str) -> None:
    assert parse_money(text) is None


def test_submitted_amount_wins() -> None:
    result = determine_claimed_amount("Estimated Damage: $5.00", Decimal("99"))

    assert (result.amount, result.source) == (Decimal("99"), AmountSource.SUBMITTED)


def test_labelled_field_is_used_next() -> None:
    result = determine_claimed_amount(fixture_text("claim_covered.txt"), None)

    assert (result.amount, result.source) == (Decimal("4200.00"), AmountSource.LABELLED_FIELD)


def test_a_single_unlabelled_figure_is_accepted() -> None:
    result = determine_claimed_amount("The repair will cost $800 in total.", None)

    assert (result.amount, result.source) == (Decimal("800"), AmountSource.SINGLE_FIGURE)


def test_several_unlabelled_figures_conflict() -> None:
    result = determine_claimed_amount("It cost $800 or maybe $900.", None)

    assert (result.amount, result.source) == (None, AmountSource.CONFLICTING_FIGURES)


def test_conflicting_labelled_fields_give_no_amount() -> None:
    text = "Estimated Damage: $100\nClaimed Amount: $200"

    assert determine_claimed_amount(text, None).source is AmountSource.CONFLICTING_FIGURES


def test_no_figure_means_not_found() -> None:
    result = determine_claimed_amount(fixture_text("claim_no_amount.txt"), None)

    assert (result.amount, result.source) == (None, AmountSource.NOT_FOUND)


def test_unparseable_labelled_field_is_reported() -> None:
    result = determine_claimed_amount("Estimated Damage: to be confirmed", None)

    assert (result.amount, result.source) == (None, AmountSource.UNPARSEABLE)


def test_verified_extracted_amount_fills_a_missing_amount() -> None:
    current = determine_claimed_amount("Roof repair, two thousand.", None)

    result = reconcile_extracted_amount(current, "$2,000")

    assert (result.amount, result.source) == (Decimal("2000"), AmountSource.EXTRACTED)


def test_extracted_amount_that_disagrees_conflicts() -> None:
    current = determine_claimed_amount("Estimated Damage: $4,200", None)

    result = reconcile_extracted_amount(current, "$4,000")

    assert (result.amount, result.source) == (None, AmountSource.CONFLICTING_FIGURES)


def test_extracted_amount_that_agrees_changes_nothing() -> None:
    current = determine_claimed_amount("Estimated Damage: $4,200", None)

    assert reconcile_extracted_amount(current, "$4,200") == current


def test_submitted_amount_is_never_overridden() -> None:
    current = determine_claimed_amount("text", Decimal("10"))

    assert reconcile_extracted_amount(current, "$99") == current


def test_itemized_lines_are_parsed_in_order() -> None:
    items = parse_items(fixture_text("claim_partial.txt"))

    assert [(i.index, i.description, i.amount) for i in items] == [
        (0, "Sofa and armchairs", Decimal("3000.00")),
        (1, "Television and audio equipment", Decimal("9000.00")),
    ]
