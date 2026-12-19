from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.conftest import StartApp, fixture_text
from tests.scripted_model import ScriptedModelClient
from tests.scripts import (
    claim_extraction_reply,
    decision_reply,
    policy_extraction_reply,
    with_selection,
)

POLICY = fixture_text("policy_homeowner.md")


class Flow:
    def __init__(self, start_app: StartApp, claim_reply: str, decide: list[str] | None = None):
        self.extract = ScriptedModelClient("extract", [policy_extraction_reply(), claim_reply])
        self.decide = ScriptedModelClient("decide", with_selection(decide) if decide else [])
        self.client = start_app(DspyCoverageReasoner(self.extract, self.decide)).client

    def run(self, claim_text: str) -> dict[str, object]:
        policy = self.client.post_text("/policies", POLICY, "text/markdown").json()
        claim = self.client.post_text("/claims", claim_text).json()
        reply = self.client.post_json(
            "/validate", {"claim_id": claim["claim_id"], "policy_id": policy["policy_id"]}
        )
        assert reply.status == 200, reply.body
        return reply.json()


def sources(body: dict[str, object]) -> set[tuple[object, object]]:
    return {(e["source"], e["field"]) for e in body["evidence"]}  # type: ignore[attr-defined,union-attr]


def test_a_clear_holder_mismatch_is_not_covered_without_asking_the_model(
    start_app: StartApp,
) -> None:
    flow = Flow(start_app, claim_extraction_reply(claimant="John Smith"))

    body = flow.run(fixture_text("claim_wrong_holder.txt"))

    assert body["decision"] == "NOT_COVERED"
    assert body["context_mode"] == "not_used"
    assert "John Smith" in str(body["notes"]) and "Maria Alvarez" in str(body["notes"])
    assert {("policy_field", "holder"), ("claim_field", "claimant")} <= sources(body)
    assert body["deductible"] is None
    assert flow.decide.requests == []
    for item in body["evidence"]:  # type: ignore[attr-defined,union-attr]
        assert item["quote"] in POLICY + fixture_text("claim_wrong_holder.txt")


def test_an_incident_outside_the_policy_period_is_not_covered(start_app: StartApp) -> None:
    flow = Flow(
        start_app,
        claim_extraction_reply(incident_date="3 February 2027", reported_date="5 February 2027"),
    )

    body = flow.run(fixture_text("claim_outside_period.txt"))

    assert body["decision"] == "NOT_COVERED"
    assert body["context_mode"] == "not_used"
    assert ("policy_field", "period") in sources(body)
    assert ("claim_field", "incident_date") in sources(body)
    assert flow.decide.requests == []


def test_unclear_or_missing_eligibility_data_is_uncertain(start_app: StartApp) -> None:
    initials = Flow(start_app, claim_extraction_reply(claimant="M. Alvarez"))
    body = initials.run(
        "Claimant: M. Alvarez\nDate of Incident: 10 March 2026\nEstimated Damage: $500\n"
        "Description: A pipe burst."
    )
    assert body["decision"] == "UNCERTAIN"
    assert "claimant" in str(body["notes"]).lower()
    assert initials.decide.requests == []

    no_date = Flow(start_app, claim_extraction_reply(incident_date=None))
    body = no_date.run(
        "Claimant: Maria Alvarez\nEstimated Damage: $500\nDescription: A pipe burst."
    )
    assert body["decision"] == "UNCERTAIN"
    assert "incident date" in str(body["notes"]).lower()
    assert no_date.decide.requests == []


def test_a_missed_reporting_deadline_blocks_coverage_even_if_the_model_said_covered(
    start_app: StartApp,
) -> None:
    flow = Flow(
        start_app,
        claim_extraction_reply(incident_date="1 March 2026", reported_date="20 May 2026"),
        [decision_reply()],  # the model says COVERED and "satisfied" for condition 3.1
    )

    body = flow.run(fixture_text("claim_late_report.txt"))

    assert body["decision"] == "NOT_COVERED"
    assert body["deductible"] is None and body["payable_amount"] is None
    quotes = [e["quote"] for e in body["evidence"]]  # type: ignore[attr-defined,union-attr]
    assert any("within 30 days of the incident" in q for q in quotes)
    assert "deadline" in str(body["notes"]).lower() or "30 days" in str(body["notes"])
    assert len(flow.decide.requests) == 2  # review and judgment ran; code overrode the condition


def test_an_unknown_condition_makes_the_decision_uncertain(start_app: StartApp) -> None:
    reply = decision_reply(
        condition_verdicts=[
            {"clause_id": "3.1", "verdict": "satisfied"},
            {"clause_id": "3.2", "verdict": "unknown"},
        ]
    )
    flow = Flow(start_app, claim_extraction_reply(), [reply])

    body = flow.run(fixture_text("claim_covered.txt"))

    assert body["decision"] == "UNCERTAIN"
    assert "3.2" in str(body["notes"])


def test_a_missing_condition_verdict_is_uncertain_and_not_satisfied_blocks_coverage(
    start_app: StartApp,
) -> None:
    missing = decision_reply(condition_verdicts=[])
    flow = Flow(start_app, claim_extraction_reply(), [missing])
    body = flow.run(fixture_text("claim_covered.txt"))
    assert body["decision"] == "UNCERTAIN"
    assert "3.2" in str(body["notes"])

    blocked = decision_reply(
        condition_verdicts=[
            {"clause_id": "3.1", "verdict": "satisfied"},
            {"clause_id": "3.2", "verdict": "not_satisfied"},
        ]
    )
    flow = Flow(start_app, claim_extraction_reply(), [blocked])
    body = flow.run(fixture_text("claim_covered.txt"))
    assert body["decision"] == "NOT_COVERED"
    assert any(
        "reasonable steps" in e["quote"]
        for e in body["evidence"]  # type: ignore[attr-defined,union-attr]
    )


def test_a_routine_condition_the_claim_is_silent_about_leaves_the_claim_covered(
    start_app: StartApp,
) -> None:
    reply = decision_reply(
        condition_verdicts=[
            {"clause_id": "3.1", "verdict": "satisfied"},
            {"clause_id": "3.2", "verdict": "unverified"},
        ],
        confidence=0.99,
    )
    flow = Flow(start_app, claim_extraction_reply(), [reply])

    body = flow.run(fixture_text("claim_covered.txt"))

    assert body["decision"] == "COVERED"
    assert body["confidence"] == 0.8
    assert "could not be verified" in str(body["notes"]) and "3.2" in str(body["notes"])
