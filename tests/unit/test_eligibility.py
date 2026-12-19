from datetime import date

import pytest

from claim_validator.eligibility.holder import NameMatch, match_names
from claim_validator.eligibility.period import PeriodCheck, check_period
from tests.factories import ready_claim, ready_policy


@pytest.mark.parametrize(
    ("holder", "claimant"),
    [
        ("Maria Alvarez", "Maria Alvarez"),
        ("Maria Alvarez", "MARIA ALVAREZ"),
        ("Maria Alvarez", "Alvarez, Maria"),
        ("Maria Alvarez", "Ms. Maria Alvarez"),
        ("Maria  Alvarez", "Maria Alvarez."),
    ],
)
def test_the_same_name_in_another_format_matches(holder: str, claimant: str) -> None:
    assert match_names(holder, claimant) is NameMatch.MATCH


@pytest.mark.parametrize(
    ("holder", "claimant"),
    [("Maria Alvarez", "John Smith"), ("Priya Nair", "Tomas Berg")],
)
def test_names_with_nothing_in_common_are_a_clear_mismatch(holder: str, claimant: str) -> None:
    assert match_names(holder, claimant) is NameMatch.MISMATCH


@pytest.mark.parametrize(
    ("holder", "claimant"),
    [
        ("Maria Alvarez", "M. Alvarez"),
        ("Maria Alvarez", "Maria"),
        ("Maria Alvarez", "Maria Alvarez-Smith"),
        ("Northwind Traders Ltd", "Maria Alvarez"),
        ("Maria Alvarez", "Acme Holdings LLC"),
        ("Maria Alvarez", None),
        (None, "Maria Alvarez"),
        (None, None),
        ("   ", "Maria Alvarez"),
    ],
)
def test_partial_overlap_company_names_or_missing_names_are_unclear(
    holder: str | None, claimant: str | None
) -> None:
    assert match_names(holder, claimant) is NameMatch.UNCLEAR


def test_an_incident_inside_the_period_passes_including_the_boundaries() -> None:
    policy = ready_policy(period=(date(2026, 1, 1), date(2026, 12, 31)))

    for day in (date(2026, 1, 1), date(2026, 6, 15), date(2026, 12, 31)):
        assert check_period(policy, ready_claim(incident=day)) is PeriodCheck.INSIDE


def test_an_incident_outside_the_period_is_flagged() -> None:
    policy = ready_policy(period=(date(2026, 1, 1), date(2026, 12, 31)))

    assert check_period(policy, ready_claim(incident=date(2025, 12, 31))) is PeriodCheck.OUTSIDE
    assert check_period(policy, ready_claim(incident=date(2027, 1, 1))) is PeriodCheck.OUTSIDE


def test_a_missing_period_or_incident_date_is_unknown() -> None:
    assert check_period(ready_policy(period=None), ready_claim()) is PeriodCheck.UNKNOWN
    assert check_period(ready_policy(), ready_claim(incident=None)) is PeriodCheck.UNKNOWN
