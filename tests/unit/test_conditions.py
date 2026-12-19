from datetime import date

import pytest

from claim_validator.eligibility.deadlines import (
    code_condition_verdicts,
    evaluate_deadline,
    parse_deadline_amount,
)
from claim_validator.models import Clause, ClauseKind
from claim_validator.schemas import ConditionVerdict
from tests.conftest import fixture_text
from tests.factories import ready_claim, ready_policy

SATISFIED = ConditionVerdict.SATISFIED
NOT_SATISFIED = ConditionVerdict.NOT_SATISFIED
UNKNOWN = ConditionVerdict.UNKNOWN


@pytest.mark.parametrize(
    ("clause", "incident", "reported", "expected"),
    [
        ("report within 30 days of the incident", date(2026, 3, 1), date(2026, 3, 31), SATISFIED),
        (
            "report within 30 days of the incident",
            date(2026, 3, 1),
            date(2026, 4, 1),
            NOT_SATISFIED,
        ),
        ("notify us within 2 weeks after the loss", date(2026, 3, 1), date(2026, 3, 15), SATISFIED),
        (
            "notify us within 2 weeks after the loss",
            date(2026, 3, 1),
            date(2026, 3, 16),
            NOT_SATISFIED,
        ),
        (
            "claims must be made no later than 3 months after the event",
            date(2026, 1, 31),
            date(2026, 4, 30),
            SATISFIED,
        ),
        (
            "claims must be made no later than 3 months after the event",
            date(2026, 1, 31),
            date(2026, 5, 1),
            NOT_SATISFIED,
        ),
        ("tell us within 48 hours of the damage", date(2026, 3, 1), date(2026, 3, 3), SATISFIED),
        (
            "tell us within 48 hours of the damage",
            date(2026, 3, 1),
            date(2026, 3, 4),
            NOT_SATISFIED,
        ),
    ],
)
def test_deadline_clauses_are_decided_by_date_arithmetic(
    clause: str, incident: date, reported: date, expected: ConditionVerdict
) -> None:
    assert evaluate_deadline(clause, incident, reported) is expected


def test_a_missing_or_inconsistent_date_makes_the_deadline_unknown() -> None:
    text = "report within 30 days of the incident"

    assert evaluate_deadline(text, None, date(2026, 3, 1)) is UNKNOWN
    assert evaluate_deadline(text, date(2026, 3, 1), None) is UNKNOWN
    assert evaluate_deadline(text, date(2026, 3, 10), date(2026, 3, 1)) is UNKNOWN


@pytest.mark.parametrize(
    "text",
    ["You must take reasonable steps to protect the property.", "within the dwelling", "30 days"],
)
def test_clauses_that_are_not_deadlines_are_left_to_the_model(text: str) -> None:
    assert evaluate_deadline(text, date(2026, 3, 1), date(2026, 3, 2)) is None


def test_only_recognized_condition_clauses_get_a_code_verdict() -> None:
    policy = ready_policy()

    on_time = code_condition_verdicts(policy, ready_claim())
    late = code_condition_verdicts(
        policy,
        ready_claim(
            fixture_text("claim_late_report.txt"),
            incident=date(2026, 3, 1),
            reported=date(2026, 5, 20),
        ),
    )
    no_report_date = code_condition_verdicts(policy, ready_claim(reported=None))

    assert on_time == {"3.1": SATISFIED}  # 3.2 is not a deadline
    assert late == {"3.1": NOT_SATISFIED}
    assert no_report_date == {"3.1": UNKNOWN}


@pytest.mark.parametrize(
    "wording",
    ["within thirty (30) days of the date of loss", "within 30 days of the date of loss"],
)
def test_a_stored_deadline_decides_wordings_the_pattern_does_not_match(wording: str) -> None:

    clause = Clause(
        clause_id="4.1",
        kind=ClauseKind.CONDITION,
        text=f"Report the claim {wording}.",
        deadline_amount=30,
        deadline_unit="day",
    )
    policy = ready_policy().model_copy(update={"clauses": [clause]})

    assert evaluate_deadline(clause.text, date(2026, 3, 1), date(2026, 3, 2)) is None
    on_time = ready_claim(incident=date(2026, 3, 1), reported=date(2026, 3, 31))
    late = ready_claim(incident=date(2026, 3, 1), reported=date(2026, 4, 1))
    assert code_condition_verdicts(policy, on_time) == {"4.1": SATISFIED}
    assert code_condition_verdicts(policy, late) == {"4.1": NOT_SATISFIED}


@pytest.mark.parametrize(
    ("text", "expected"),
    [("30", 30), ("(30)", 30), ("thirty", 30), ("Twenty-one", 21), ("zero", None), ("many", None)],
)
def test_deadline_amounts_are_parsed_from_digits_or_words(text: str, expected: int | None) -> None:

    assert parse_deadline_amount(text) == expected
