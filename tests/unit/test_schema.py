import pytest
from pydantic import ValidationError

from claim_validator.schemas import ClaimExtraction, PolicyExtraction, ReasonerOutput


def base() -> dict[str, object]:
    return {"decision": "COVERED", "confidence": 0.5}


@pytest.mark.parametrize("decision", ["MAYBE", "covered", "", None, 3])
def test_decision_must_be_one_of_the_four_values(decision: object) -> None:
    with pytest.raises(ValidationError):
        ReasonerOutput.model_validate({**base(), "decision": decision})


@pytest.mark.parametrize("verdict", ["applied", "Applies", "unknown"])
def test_restriction_verdicts_use_their_own_vocabulary(verdict: str) -> None:
    bad = {**base(), "restriction_verdicts": [{"clause_id": "2.1", "verdict": verdict}]}

    with pytest.raises(ValidationError):
        ReasonerOutput.model_validate(bad)


@pytest.mark.parametrize("verdict", ["applies", "may_apply", "does_not_apply"])
def test_condition_verdicts_reject_restriction_words(verdict: str) -> None:
    bad = {**base(), "condition_verdicts": [{"clause_id": "3.1", "verdict": verdict}]}

    with pytest.raises(ValidationError):
        ReasonerOutput.model_validate(bad)


def test_evidence_needs_both_a_clause_and_a_quote() -> None:
    with pytest.raises(ValidationError):
        ReasonerOutput.model_validate({**base(), "evidence": [{"clause_id": "1.1"}]})


@pytest.mark.parametrize("confidence", [-0.01, 1.01, "high", None])
def test_confidence_is_a_number_from_zero_to_one(confidence: object) -> None:
    with pytest.raises(ValidationError):
        ReasonerOutput.model_validate({**base(), "confidence": confidence})


def test_boundary_confidences_are_allowed() -> None:
    for value in (0, 0.0, 1, 1.0):
        assert ReasonerOutput.model_validate({**base(), "confidence": value}).confidence == value


def test_extraction_kinds_must_be_known() -> None:
    with pytest.raises(ValidationError):
        PolicyExtraction.model_validate(
            {"clauses": [{"clause_id": "1.1", "kind": "other2", "text": "We cover fire."}]}
        )
    with pytest.raises(ValidationError):
        ClaimExtraction.model_validate({"items": [{"amount": "$5"}]})


def test_condition_verdicts_accept_unverified_for_routine_conditions() -> None:
    output = ReasonerOutput.model_validate(
        {**base(), "condition_verdicts": [{"clause_id": "3.2", "verdict": "unverified"}]}
    )

    assert output.condition_verdicts[0].verdict.value == "unverified"
