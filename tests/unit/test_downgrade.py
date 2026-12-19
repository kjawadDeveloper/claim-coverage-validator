from pathlib import Path

import pytest

from claim_validator.decision import build_decision, invalid_output_decision
from claim_validator.pipeline import ValidationPipeline
from claim_validator.reasoning.base import InvalidModelOutputError
from claim_validator.schemas import Decision
from claim_validator.storage import SqliteRepository
from tests.factories import covered_output, ready_claim, ready_policy
from tests.fakes import FakeReasoner

FLOOD = {"clause_id": "2.1", "quote": "We do not cover loss caused by flood"}


@pytest.mark.parametrize(
    "overrides",
    [
        {"evidence": []},
        {"evidence": [{"clause_id": "1.1", "quote": "We cover absolutely everything"}]},
        {"evidence": [{"clause_id": "9.9", "quote": "x"}]},
        {"coverage_clause_ids": ["9.9"]},
        {"deductible_clause_id": "9.9"},
        {"restriction_verdicts": [{"clause_id": "8.8", "verdict": "does_not_apply"}]},
        {"decision": "PARTIAL"},
    ],
)
def test_every_downgrade_is_uncertain_explained_and_never_confident(
    overrides: dict[str, object],
) -> None:
    decision = build_decision(covered_output(**overrides), ready_policy(), ready_claim())

    assert decision.decision is Decision.UNCERTAIN
    assert decision.notes.strip()
    assert decision.confidence <= 0.3
    assert decision.deductible is None and decision.payable_amount is None
    assert decision.covered_amount is None and decision.excluded_amount is None


def test_unknown_clause_ids_are_named_in_the_notes() -> None:
    decision = build_decision(
        covered_output(coverage_clause_ids=["9.9"]), ready_policy(), ready_claim()
    )

    assert "9.9" in decision.notes


def test_a_model_that_says_uncertain_keeps_its_own_explanation() -> None:
    output = covered_output(decision="UNCERTAIN", notes="The cause of the stains is unknown.")

    decision = build_decision(output, ready_policy(), ready_claim())

    assert decision.decision is Decision.UNCERTAIN
    assert "cause of the stains is unknown" in decision.notes
    assert decision.confidence == 0.9  # the model's own confidence in being unsure


def test_invalid_model_output_becomes_an_explained_uncertain_decision() -> None:
    decision = invalid_output_decision("decide: bad JSON", "full")

    assert decision.decision is Decision.UNCERTAIN
    assert "could not be validated" in decision.notes
    assert "bad JSON" in decision.notes
    assert decision.confidence == 0.0
    assert decision.evidence == []


def test_the_pipeline_turns_unusable_model_output_into_uncertain_not_an_error(
    tmp_path: object,
) -> None:

    repo = SqliteRepository(Path(str(tmp_path)) / "db.sqlite")
    repo.save_policy(ready_policy())
    repo.save_claim(ready_claim())
    reasoner = FakeReasoner(decision=InvalidModelOutputError("decide: garbage"))

    decision = ValidationPipeline(repo, reasoner).validate("clm_1", "pol_1")

    assert decision.decision is Decision.UNCERTAIN
    assert "garbage" in decision.notes
    assert len(reasoner.decision_requests) == 1
