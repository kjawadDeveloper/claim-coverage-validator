import json
from decimal import Decimal

import pytest

from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.conftest import StartApp, fixture_text
from tests.scripted_model import ScriptedModelClient, unavailable
from tests.scripts import (
    claim_extraction_reply,
    decision_reply,
    policy_extraction_reply,
    with_selection,
)


class Flow:
    def __init__(self, start_app: StartApp, decide: list[str], claim_reply: str | None = None):
        self.extract = ScriptedModelClient(
            "extract", [policy_extraction_reply(), claim_reply or claim_extraction_reply()]
        )
        self.decide = ScriptedModelClient("decide", decide)
        self.client = start_app(DspyCoverageReasoner(self.extract, self.decide)).client

    def run(self, claim_text: str | None = None):  # type: ignore[no-untyped-def]
        policy = self.client.post_text(
            "/policies", fixture_text("policy_homeowner.md"), "text/markdown"
        ).json()
        claim = self.client.post_text(
            "/claims", claim_text or fixture_text("claim_covered.txt")
        ).json()
        return self.client.post_json(
            "/validate", {"claim_id": claim["claim_id"], "policy_id": policy["policy_id"]}
        )


def start(start_app: StartApp):  # type: ignore[no-untyped-def]
    return start_app(DspyCoverageReasoner(ScriptedModelClient("e"), ScriptedModelClient("d")))


def test_only_the_three_public_endpoints_are_exposed(start_app: StartApp) -> None:
    app = start(start_app)

    spec = app.client.request("GET", "/openapi.json").json()

    paths: dict[str, dict[str, object]] = spec["paths"]  # type: ignore[assignment]
    assert {path: sorted(methods) for path, methods in paths.items()} == {
        "/policies": ["post"],
        "/claims": ["post"],
        "/validate": ["post"],
    }


def test_documentation_pages_and_admin_routes_are_not_served(start_app: StartApp) -> None:
    app = start(start_app)

    for path in ("/docs", "/redoc", "/reset", "/policies/reset"):
        assert app.client.request("GET", path).status in (404, 405)


def test_validate_response_declares_the_decision_fields(start_app: StartApp) -> None:
    app = start(start_app)
    spec = app.client.request("GET", "/openapi.json").json()
    schemas = spec["components"]["schemas"]  # type: ignore[index]

    decision = schemas["CoverageDecision"]  # type: ignore[index]

    assert {
        "decision",
        "applicable_coverage",
        "applicable_exclusions",
        "deductible",
        "evidence",
        "confidence",
        "notes",
        "context_mode",
        "covered_amount",
        "excluded_amount",
        "payable_amount",
    } <= set(decision["properties"])
    assert decision["properties"]["confidence"]["maximum"] == 1.0


def test_validation_errors_use_the_error_envelope(start_app: StartApp) -> None:
    app = start(start_app)

    reply = app.client.post_json("/validate", {"claim_id": "x"})

    assert reply.status == 422
    assert reply.json()["error"]["code"] == "invalid_input"  # type: ignore[index]


RESPONSE_FIELDS = {
    "decision",
    "applicable_coverage",
    "applicable_exclusions",
    "deductible",
    "covered_amount",
    "excluded_amount",
    "payable_amount",
    "evidence",
    "confidence",
    "context_mode",
    "notes",
}
RESTRICTIONS = [
    {"clause_id": c, "verdict": "does_not_apply"} for c in ("coverage", "2.1", "2.2", "2.3")
]


def verdicts(**changes: str) -> list[dict[str, str]]:
    return [{**v, "verdict": changes.get(v["clause_id"], v["verdict"])} for v in RESTRICTIONS]


def partial_claim_reply() -> str:
    reply = json.loads(
        claim_extraction_reply("Maria Alvarez", "22 July 2026", "24 July 2026", "$12,000.00")
    )
    reply["result"]["damage"]["items"] = [
        {"description": "Sofa and armchairs", "amount": "$3,000.00"},
        {"description": "Television and audio equipment", "amount": "$9,000.00"},
    ]
    return json.dumps(reply)


CASES = {
    "COVERED": (decision_reply(), "claim_covered.txt", None),
    "NOT_COVERED": (
        decision_reply(
            decision="NOT_COVERED",
            restriction_verdicts=verdicts(**{"2.1": "applies"}),
            evidence=[{"clause_id": "2.1", "quote": "We do not cover loss caused by flood"}],
        ),
        "claim_excluded.txt",
        claim_extraction_reply("Maria Alvarez", "18 June 2026", "20 June 2026", "$6,000.00"),
    ),
    "PARTIAL": (
        decision_reply(
            decision="PARTIAL",
            excluded_item_indexes=[0],
        ),
        "claim_partial.txt",
        partial_claim_reply(),
    ),
    "UNCERTAIN": (
        decision_reply(decision="UNCERTAIN", evidence=[], notes="The facts are unclear."),
        "claim_covered.txt",
        None,
    ),
}


@pytest.mark.parametrize("decision", list(CASES))
def test_validate_keeps_its_response_fields_and_invariants_for_every_decision(
    start_app: StartApp, decision: str
) -> None:
    reply, claim_file, claim_reply = CASES[decision]
    flow = Flow(start_app, with_selection([reply]), claim_reply=claim_reply)

    response = flow.run(claim_text=fixture_text(claim_file))

    assert response.status == 200
    body = response.json()
    assert set(body) == RESPONSE_FIELDS
    assert body["decision"] == decision
    assert 0.0 <= body["confidence"] <= 1.0 and body["context_mode"] == "full"
    pays = decision in ("COVERED", "PARTIAL")
    assert (body["deductible"] is not None) == pays
    assert (body["payable_amount"] is not None) == pays
    assert (body["covered_amount"] is not None) == (decision == "PARTIAL")
    if decision == "PARTIAL":
        total = Decimal(str(body["covered_amount"])) + Decimal(str(body["excluded_amount"]))
        assert total == Decimal("12000")
    if decision == "UNCERTAIN":
        assert body["notes"].strip()


def test_unknown_ids_are_404_before_any_model_call(start_app: StartApp) -> None:
    extract, decide = ScriptedModelClient("extract"), ScriptedModelClient("decide")
    app = start_app(DspyCoverageReasoner(extract, decide))

    reply = app.client.post_json("/validate", {"claim_id": "clm_nope", "policy_id": "pol_nope"})

    assert reply.status == 404
    assert extract.requests == [] and decide.requests == []


def test_a_provider_outage_is_503_with_no_decision(start_app: StartApp) -> None:
    flow = Flow(start_app, [unavailable()])

    reply = flow.run()

    assert reply.status == 503
    assert set(reply.json()) == {"error"}
