import os
from decimal import Decimal

import pytest
from tests.conftest import StartApp, fixture_text

from claim_validator.config import Settings
from claim_validator.reasoning.factory import build_reasoner

pytestmark = pytest.mark.anthropic
POLICY = fixture_text("policy_homeowner.md")
CLAIM = fixture_text("claim_covered.txt")


def test_real_anthropic_flow_returns_a_structured_decision_with_verbatim_evidence(
    start_app: StartApp,
) -> None:
    settings = Settings.from_env(os.environ)
    assert settings.anthropic_api_key
    app = start_app(
        build_reasoner(settings),
        ANTHROPIC_API_KEY=settings.anthropic_api_key,
        ANTHROPIC_MODEL=settings.anthropic_model,
        ANTHROPIC_EXTRACT_MODEL=settings.extract_model,
        ANTHROPIC_DECISION_MODEL=settings.decision_model,
    )

    policy = app.client.post_text("/policies", POLICY, "text/markdown")
    claim = app.client.post_text("/claims", CLAIM)
    assert policy.status == claim.status == 201

    result = app.client.post_json(
        "/validate", {"policy_id": policy.json()["policy_id"], "claim_id": claim.json()["claim_id"]}
    )

    assert result.status == 200
    body = result.json()
    assert body["decision"] in {"COVERED", "NOT_COVERED", "PARTIAL", "UNCERTAIN"}
    assert isinstance(body["confidence"], (int, float)) and 0 <= body["confidence"] <= 1
    assert isinstance(body["notes"], str)
    for evidence in body["evidence"]:
        assert evidence["quote"] in POLICY


CAR_POLICY = fixture_text("policy_car.txt")


@pytest.mark.parametrize(
    ("claim_file", "decision", "exclusion"),
    [
        ("claim_track_day.txt", "UNCERTAIN", "Article 5.2"),
        ("claim_dui_barrier.txt", "NOT_COVERED", "Article 5.3"),
        ("claim_rear_end.txt", "COVERED", None),
    ],
)
def test_real_anthropic_flow_decides_the_car_claims(
    start_app: StartApp, claim_file: str, decision: str, exclusion: str | None
) -> None:
    settings = Settings.from_env(os.environ)
    assert settings.anthropic_api_key
    app = start_app(
        build_reasoner(settings),
        ANTHROPIC_API_KEY=settings.anthropic_api_key,
        ANTHROPIC_MODEL=settings.anthropic_model,
        ANTHROPIC_EXTRACT_MODEL=settings.extract_model,
        ANTHROPIC_DECISION_MODEL=settings.decision_model,
    )

    policy = app.client.post_text("/policies", CAR_POLICY)
    claim = app.client.post_text("/claims", fixture_text(claim_file))
    assert policy.status == claim.status == 201

    result = app.client.post_json(
        "/validate", {"policy_id": policy.json()["policy_id"], "claim_id": claim.json()["claim_id"]}
    )

    assert result.status == 200
    body = result.json()
    assert body["decision"] == decision
    exclusions = {e["clause_id"] for e in body["applicable_exclusions"]}
    if exclusion is None:
        assert not exclusions
    else:
        assert exclusion in exclusions


def test_real_anthropic_flow_waives_the_deductible_when_the_other_driver_is_at_fault(
    start_app: StartApp,
) -> None:
    settings = Settings.from_env(os.environ)
    assert settings.anthropic_api_key
    app = start_app(
        build_reasoner(settings),
        ANTHROPIC_API_KEY=settings.anthropic_api_key,
        ANTHROPIC_MODEL=settings.anthropic_model,
        ANTHROPIC_EXTRACT_MODEL=settings.extract_model,
        ANTHROPIC_DECISION_MODEL=settings.decision_model,
    )

    policy = app.client.post_text("/policies", CAR_POLICY)
    claim = app.client.post_text("/claims", fixture_text("claim_rear_end.txt"))
    result = app.client.post_json(
        "/validate", {"policy_id": policy.json()["policy_id"], "claim_id": claim.json()["claim_id"]}
    )

    body = result.json()
    assert body["decision"] == "COVERED"
    assert Decimal(body["deductible"]) == 0
    assert Decimal(body["payable_amount"]) == Decimal("3400")
