from decimal import Decimal

from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.conftest import StartApp, fixture_text
from tests.scripted_model import ScriptedModelClient
from tests.scripts import (
    claim_extraction_reply,
    decision_reply,
    policy_extraction_reply,
    with_selection,
)


def start_with_scripts(
    start_app: StartApp, extract: list[str], decide: list[str]
) -> tuple[object, ScriptedModelClient, ScriptedModelClient]:
    extract_client = ScriptedModelClient("extract", extract)
    decide_client = ScriptedModelClient("decide", with_selection(decide) if decide else [])
    reasoner = DspyCoverageReasoner(extract_client, decide_client)
    return start_app(reasoner), extract_client, decide_client


def test_full_covered_flow_over_http(start_app: StartApp) -> None:
    app, extract, decide = start_with_scripts(
        start_app,
        [policy_extraction_reply(), claim_extraction_reply()],
        [decision_reply()],
    )
    policy_text = fixture_text("policy_homeowner.md")

    policy = app.client.post_text("/policies", policy_text, "text/markdown")  # type: ignore[attr-defined]
    assert policy.status == 201
    policy_body = policy.json()
    assert policy_body["extraction_status"] == "ready"
    assert policy_body["holder"] == "Maria Alvarez"
    clause_ids = [c["clause_id"] for c in policy_body["clauses"]]
    assert clause_ids[:2] == ["coverage", "deductible"]
    assert {c["clause_id"]: c["kind"] for c in policy_body["clauses"]}["2.1"] == "exclusion"

    claim = app.client.post_text("/claims", fixture_text("claim_covered.txt"))  # type: ignore[attr-defined]
    assert claim.status == 201
    claim_body = claim.json()
    assert claim_body["extraction_status"] == "ready"
    assert Decimal(str(claim_body["claimed_amount"])) == Decimal("4200.00")
    assert claim_body["amount_source"] == "labelled_field"

    reply = app.client.post_json(  # type: ignore[attr-defined]
        "/validate",
        {"claim_id": claim_body["claim_id"], "policy_id": policy_body["policy_id"]},
    )

    assert reply.status == 200
    body = reply.json()
    assert body["decision"] == "COVERED"
    assert Decimal(str(body["deductible"])) == Decimal("500")
    assert Decimal(str(body["payable_amount"])) == Decimal("3700.00")
    assert body["context_mode"] == "full"
    assert body["evidence"]
    for item in body["evidence"]:
        assert item["quote"] in policy_text
    assert body["applicable_coverage"] == [{"clause_id": "coverage", "section": ""}]
    assert len(extract.requests) == 2
    assert len(decide.requests) == 2  # one selection, one separate judgment


def test_policies_are_accepted_as_json_plain_and_markdown(start_app: StartApp) -> None:
    app, _, _ = start_with_scripts(start_app, [policy_extraction_reply()] * 3, [])
    text = fixture_text("policy_homeowner.md")

    as_json = app.client.post_json("/policies", {"text": text, "name": "Home"})  # type: ignore[attr-defined]
    as_plain = app.client.post_text("/policies", text, "text/plain")  # type: ignore[attr-defined]
    as_markdown = app.client.post_text("/policies", text, "text/markdown; charset=utf-8")  # type: ignore[attr-defined]

    assert (as_json.status, as_plain.status, as_markdown.status) == (201, 201, 201)
    assert as_json.json()["policy_id"] != as_plain.json()["policy_id"]
    stored = app.repository.get_policy(str(as_plain.json()["policy_id"]))  # type: ignore[attr-defined]
    assert stored is not None and stored.text == text
