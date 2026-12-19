import logging

import pytest

from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.conftest import StartApp, fixture_text
from tests.scripted_model import ScriptedModelClient
from tests.scripts import claim_extraction_reply, policy_extraction_reply


@pytest.mark.parametrize("enabled", [False, True])
def test_api_switch_controls_policy_and_claim_lifecycle_logs(
    start_app: StartApp, caplog: pytest.LogCaptureFixture, enabled: bool
) -> None:
    policy = fixture_text("policy_homeowner.md")
    claim_text = "Claimant: Synthetic Person"
    reasoner = DspyCoverageReasoner(
        ScriptedModelClient(
            "extract",
            [policy_extraction_reply(), claim_extraction_reply(claimant="Invented Other")],
        ),
        ScriptedModelClient("decide"),
    )
    app = start_app(reasoner, CLAIM_DEBUG_DOCUMENTS=str(enabled))
    with caplog.at_level(logging.INFO, logger="claim_validator"):
        policy_response = app.client.post_text("/policies", policy)
        claim_response = app.client.post_text("/claims", claim_text)
    assert policy_response.status == claim_response.status == 201
    records = [r for r in caplog.records if r.name == "claim_validator.document_debug"]
    if not enabled:
        assert records == []
        assert claim_text not in caplog.text
        return
    events = [(r.getMessage(), r.fields) for r in records]  # type: ignore[attr-defined]
    policy_id = policy_response.json()["policy_id"]
    claim_id = claim_response.json()["claim_id"]
    policy_attempt = next(
        fields
        for name, fields in events
        if name == "extraction_proposed" and fields["document_id"] == policy_id
    )
    assert "sudden and accidental discharge" in policy_attempt["data"]["coverage"]
    claim_stored = [
        fields
        for name, fields in events
        if name == "document_stored" and fields["document_id"] == claim_id
    ]
    assert claim_stored[-1]["status"] == "ready"
    assert claim_stored[-1]["data"]["text"] == claim_text
    assert claim_stored[-1]["data"]["claimant"] is None
