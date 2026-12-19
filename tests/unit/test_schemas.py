from decimal import Decimal

import pytest
from pydantic import ValidationError

from claim_validator.schemas import (
    ClaimExtraction,
    CoverageDecision,
    Decision,
    PolicyExtraction,
    ReasonerOutput,
)


def valid_output() -> dict[str, object]:
    return {
        "decision": "COVERED",
        "coverage_clause_ids": ["1.1"],
        "restriction_verdicts": [{"clause_id": "2.1", "verdict": "does_not_apply"}],
        "condition_verdicts": [],
        "conflicts": [],
        "excluded_item_indexes": [],
        "evidence": [{"clause_id": "1.1", "quote": "We cover fire."}],
        "confidence": 0.8,
        "notes": "ok",
    }


def valid_decision(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "decision": "NOT_COVERED",
        "applicable_coverage": [],
        "applicable_exclusions": [],
        "evidence": [],
        "confidence": 0.5,
        "context_mode": "full",
        "notes": "n",
    }
    values.update(overrides)
    return values


def test_reasoner_output_accepts_a_valid_document() -> None:
    output = ReasonerOutput.model_validate(valid_output())

    assert output.decision is Decision.COVERED


def test_reasoner_output_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        ReasonerOutput.model_validate({**valid_output(), "deductible": "500"})


@pytest.mark.parametrize("confidence", [-0.1, 1.1])
def test_reasoner_output_rejects_out_of_range_confidence(confidence: float) -> None:
    with pytest.raises(ValidationError):
        ReasonerOutput.model_validate({**valid_output(), "confidence": confidence})


def test_reasoner_output_rejects_unknown_verdicts() -> None:
    bad = {**valid_output(), "restriction_verdicts": [{"clause_id": "2.1", "verdict": "maybe"}]}

    with pytest.raises(ValidationError):
        ReasonerOutput.model_validate(bad)


def test_extraction_schemas_reject_unknown_fields_and_normalized_values() -> None:
    with pytest.raises(ValidationError):
        PolicyExtraction.model_validate(
            {"holder": None, "policy_number": None, "period": None, "clauses": [], "x": 1}
        )
    with pytest.raises(ValidationError):
        ClaimExtraction.model_validate(
            {
                "claimant": None,
                "incident_date": None,
                "reported_date": None,
                "amount": 5,
                "items": [],
            }
        )


def test_deductible_only_allowed_for_covered_or_partial() -> None:
    with pytest.raises(ValidationError):
        CoverageDecision.model_validate(valid_decision(deductible="500"))
    ok = CoverageDecision.model_validate(
        valid_decision(decision="COVERED", deductible="500", payable_amount="100")
    )
    assert ok.deductible == Decimal("500")


def test_split_amounts_only_allowed_for_partial() -> None:
    with pytest.raises(ValidationError):
        CoverageDecision.model_validate(
            valid_decision(decision="COVERED", covered_amount="1", excluded_amount="1")
        )


def test_uncertain_decisions_must_explain_themselves() -> None:
    with pytest.raises(ValidationError):
        CoverageDecision.model_validate(valid_decision(decision="UNCERTAIN", notes=""))


def test_an_empty_policy_extraction_is_valid_and_has_every_section() -> None:
    parsed = PolicyExtraction()

    assert parsed.identification.policy_number is None
    assert parsed.policyholder.name is None and parsed.insured_risk.identifier is None
    assert parsed.financial_terms.deductible is None
    assert parsed.coverage is None and parsed.exclusions == []
    assert parsed.special_conditions == []


def test_policy_extraction_accepts_the_sectioned_shape() -> None:
    parsed = PolicyExtraction.model_validate(
        {
            "identification": {"insurer": "Invented Mutual", "period": "2026"},
            "policyholder": {"name": "Maria Alvarez"},
            "financial_terms": {"deductible": "Deductible: $500"},
            "coverage": "We cover fire.",
            "exclusions": [{"clause_id": "2.1", "text": "We exclude flood."}],
            "special_conditions": [{"text": "Deductible waived.", "effect": "waives_deductible"}],
        }
    )

    assert parsed.exclusions[0].clause_id == "2.1"
    assert parsed.special_conditions[0].clause_id is None
    assert parsed.special_conditions[0].effect == "waives_deductible"


def test_special_condition_effect_defaults_to_other() -> None:
    assert (
        PolicyExtraction.model_validate({"special_conditions": [{"text": "x"}]})
        .special_conditions[0]
        .effect
        == "other"
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"segments": []},
        {"classification_uncertainty": None},
        {"identification": {"unknown": "x"}},
        {"exclusions": [{"text": ""}]},
        {"exclusions": [{"text": "x", "clause_id": "c" * 65}]},
        {"exclusions": [{"text": "x", "effect": "other"}]},
        {"special_conditions": [{"text": "x", "effect": "nonsense"}]},
    ],
)
def test_policy_extraction_rejects_invalid_shapes(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        PolicyExtraction.model_validate(payload)


def test_extraction_note_stays_bounded() -> None:
    with pytest.raises(ValidationError):
        PolicyExtraction.model_validate({"extraction_notes": "x" * 501})
