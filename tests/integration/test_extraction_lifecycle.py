from claim_validator.models import ExtractionStatus
from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.conftest import StartApp, fixture_text
from tests.scripted_model import ScriptedModelClient, unavailable
from tests.scripts import (
    claim_extraction_reply,
    decision_reply,
    policy_extraction_reply,
    with_selection,
)

POLICY = fixture_text("policy_homeowner.md")
CLAIM = fixture_text("claim_covered.txt")


def start(start_app: StartApp, extract: list[object], decide: list[str] | None = None):  # type: ignore[no-untyped-def]
    extract_client = ScriptedModelClient("extract", extract)  # type: ignore[arg-type]
    decide_client = ScriptedModelClient("decide", with_selection(decide) if decide else [])
    app = start_app(DspyCoverageReasoner(extract_client, decide_client))
    return app, extract_client, decide_client


def ids(app, policy_reply, claim_reply):  # type: ignore[no-untyped-def]
    return policy_reply.json()["policy_id"], claim_reply.json()["claim_id"]


def test_documents_are_stored_pending_when_the_model_is_down_then_extracted_at_validation(
    start_app: StartApp,
) -> None:
    app, extract, decide = start(
        start_app, [unavailable(), unavailable(), unavailable()], [decision_reply()]
    )

    policy = app.client.post_text("/policies", POLICY, "text/markdown")
    claim = app.client.post_text("/claims", CLAIM)

    assert (policy.status, claim.status) == (201, 201)
    assert policy.json()["extraction_status"] == "pending"
    assert claim.json()["extraction_status"] == "pending"
    policy_id, claim_id = policy.json()["policy_id"], claim.json()["claim_id"]
    assert str(app.repository.get_policy(policy_id).text) == POLICY  # type: ignore[union-attr]

    down = app.client.post_json("/validate", {"claim_id": claim_id, "policy_id": policy_id})
    assert down.status == 503
    assert decide.requests == []

    extract.push(policy_extraction_reply(), claim_extraction_reply())
    up = app.client.post_json("/validate", {"claim_id": claim_id, "policy_id": policy_id})

    assert up.status == 200
    assert up.json()["decision"] == "COVERED"
    stored_policy = app.repository.get_policy(policy_id)
    stored_claim = app.repository.get_claim(claim_id)
    assert stored_policy is not None and stored_claim is not None
    assert stored_policy.extraction_status is ExtractionStatus.READY
    assert stored_claim.extraction_status is ExtractionStatus.READY
    assert stored_policy.holder == "Maria Alvarez"


def test_unusable_extraction_output_is_failed_then_uncertain_at_validation(
    start_app: StartApp,
) -> None:
    app, _, decide = start(start_app, ["garbage", claim_extraction_reply(), "garbage again"])

    policy = app.client.post_text("/policies", POLICY, "text/markdown")
    claim = app.client.post_text("/claims", CLAIM)
    assert policy.json()["extraction_status"] == "failed"
    assert claim.json()["extraction_status"] == "ready"

    reply = app.client.post_json(
        "/validate",
        {"claim_id": claim.json()["claim_id"], "policy_id": policy.json()["policy_id"]},
    )

    assert reply.status == 200
    body = reply.json()
    assert body["decision"] == "UNCERTAIN"
    assert "extraction" in str(body["notes"]).lower()
    assert body["context_mode"] == "not_used"
    assert decide.requests == []


def test_a_value_that_is_not_in_the_document_is_dropped_and_reported(
    start_app: StartApp,
) -> None:
    app, _, _ = start(
        start_app,
        [
            policy_extraction_reply(holder="Somebody Invented", policy_number="ZZ-0"),
            claim_extraction_reply(claimant="Nobody Real", amount="$9,999.99"),
        ],
    )

    policy = app.client.post_text("/policies", POLICY, "text/markdown").json()
    claim = app.client.post_text("/claims", CLAIM).json()

    assert policy["holder"] is None
    assert policy["dropped_fields"] == ["policy_number", "holder"]
    assert claim["claimant"] is None
    assert claim["dropped_fields"] == ["claimant", "amount"]
    assert str(claim["claimed_amount"]) in ("4200.00", "4200")  # code-parsed, not the model's
