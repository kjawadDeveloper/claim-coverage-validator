from datetime import date

import pytest

from claim_validator.ingestion.normalize import parse_date, parse_period


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-03-10", date(2026, 3, 10)),
        ("10 March 2026", date(2026, 3, 10)),
        ("10 Mar 2026", date(2026, 3, 10)),
        ("March 10, 2026", date(2026, 3, 10)),
        ("10th March 2026", date(2026, 3, 10)),
        ("25/12/2026", date(2026, 12, 25)),
        ("12/25/2026", date(2026, 12, 25)),
    ],
)
def test_unambiguous_dates_are_normalized(text: str, expected: date) -> None:
    assert parse_date(text) == expected


@pytest.mark.parametrize("text", ["03/04/2026", "yesterday", "31 February 2026", "", "March 2026"])
def test_ambiguous_or_invalid_dates_are_unknown(text: str) -> None:
    assert parse_date(text) is None


def test_periods_split_into_two_ordered_dates() -> None:
    assert parse_period("1 January 2026 to 31 December 2026") == (
        date(2026, 1, 1),
        date(2026, 12, 31),
    )
    assert parse_period("from 2026-01-01 until 2026-06-30") == (
        date(2026, 1, 1),
        date(2026, 6, 30),
    )
    assert parse_period("between 1 May 2026 and 30 April 2027") == (
        date(2026, 5, 1),
        date(2027, 4, 30),
    )


@pytest.mark.parametrize(
    "text", ["31 December 2026 to 1 January 2026", "1 January 2026", "soon to later", ""]
)
def test_bad_periods_are_unknown(text: str) -> None:
    assert parse_period(text) is None
