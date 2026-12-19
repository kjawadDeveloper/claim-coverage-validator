from claim_validator.verification.exclusions import missing_restriction_verdicts
from tests.factories import covered_output


def test_every_required_restriction_needs_a_verdict() -> None:
    output = covered_output(
        restriction_verdicts=[{"clause_id": "2.1", "verdict": "does_not_apply"}]
    )

    assert missing_restriction_verdicts(output, ["2.1", "2.2", "5.1"]) == ["2.2", "5.1"]


def test_complete_verdicts_have_nothing_missing() -> None:
    assert missing_restriction_verdicts(covered_output(), ["1.1", "2.1", "2.2"]) == []


def test_verdicts_for_clauses_that_were_not_required_are_ignored() -> None:
    output = covered_output(
        restriction_verdicts=[
            {"clause_id": "2.1", "verdict": "does_not_apply"},
            {"clause_id": "9.9", "verdict": "applies"},
        ]
    )

    assert missing_restriction_verdicts(output, ["2.1"]) == []
