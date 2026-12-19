import json

from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.conftest import StartApp, fixture_text
from tests.scripted_model import ScriptedModelClient
from tests.scripts import (
    claim_extraction_reply,
    decision_reply,
    policy_extraction_reply,
    selection_reply,
    with_selection,
)


class Flow:
    def __init__(
        self,
        start_app: StartApp,
        extract: list[str],
        decide: list[str],
        retries: int = 2,
        selection: str | None = None,
    ) -> None:
        self.extract = ScriptedModelClient("extract", extract)
        self.decide = ScriptedModelClient(
            "decide", [selection, *decide] if selection else with_selection(decide)
        )
        reasoner = DspyCoverageReasoner(self.extract, self.decide, max_retries=retries)
        self.client = start_app(reasoner).client

    def run(self, policy_text: str, claim_text: str) -> dict[str, object]:
        policy = self.client.post_text("/policies", policy_text, "text/markdown").json()
        claim = self.client.post_text("/claims", claim_text).json()
        reply = self.client.post_json(
            "/validate", {"claim_id": claim["claim_id"], "policy_id": policy["policy_id"]}
        )
        assert reply.status == 200, reply.body
        return reply.json()


def conflicting_policy_reply() -> str:
    text = fixture_text("policy_conflicting_endorsements.md")
    reply = json.loads(
        policy_extraction_reply("Priya Nair", "BC-5501", "1 May 2026 to 30 April 2027", text=text)
    )
    reply["result"]["special_conditions"] = [
        {"clause_id": clause_id, "text": line, "effect": "other"}
        for clause_id, line in (
            ("3.1", "3.1 Endorsement 1: Damage from collision with floating debris is covered."),
            (
                "3.2",
                "3.2 Endorsement 2: Damage from collision with floating debris is not covered.",
            ),
        )
    ]
    return json.dumps(reply)


def homeowner(
    start_app: StartApp, decide: list[str], claim: str | None = None, retries: int = 2
) -> Flow:
    extract = [policy_extraction_reply(), claim or claim_extraction_reply()]
    return Flow(start_app, extract, decide, retries)


def test_an_ambiguous_claim_is_a_successful_uncertain_result_with_reasons(
    start_app: StartApp,
) -> None:
    reply = decision_reply(
        decision="UNCERTAIN",
        evidence=[],
        notes="The stains could come from a plumbing leak (covered) or old moisture (excluded).",
        confidence=0.4,
    )

    claim = claim_extraction_reply(
        incident_date="2 April 2026", reported_date="5 April 2026", amount="$1,800.00"
    )
    body = homeowner(start_app, [reply], claim).run(
        fixture_text("policy_homeowner.md"), fixture_text("claim_ambiguous.txt")
    )

    assert body["decision"] == "UNCERTAIN"
    assert "plumbing leak" in str(body["notes"])
    assert body["deductible"] is None


def test_malformed_model_output_is_uncertain_after_the_bounded_retries(
    start_app: StartApp,
) -> None:
    flow = homeowner(start_app, ["not json", "still {not json", "nothing useful"])

    body = flow.run(fixture_text("policy_homeowner.md"), fixture_text("claim_covered.txt"))

    assert body["decision"] == "UNCERTAIN"
    assert "could not be validated" in str(body["notes"])
    assert len(flow.decide.requests) == 4  # the selection, then three judgment attempts
    assert body["deductible"] is None


def test_a_model_that_returns_unverifiable_quotes_is_never_presented_as_confident(
    start_app: StartApp,
) -> None:
    reply = decision_reply(
        evidence=[{"clause_id": "coverage", "quote": "We pay for every possible kind of loss."}],
        confidence=0.99,
    )

    body = homeowner(start_app, [reply], retries=0).run(
        fixture_text("policy_homeowner.md"), fixture_text("claim_covered.txt")
    )

    assert body["decision"] == "UNCERTAIN"
    assert body["confidence"] <= 0.3  # type: ignore[operator]
    assert body["evidence"] == []
    # The reasoner rejects the unverifiable quote first; the code-side downgrade behind it is
    # covered by the build_decision unit tests (defense in depth).
    assert "could not be validated" in str(body["notes"])
    assert "clause coverage" in str(body["notes"])


def test_a_confident_decision_without_evidence_is_downgraded(start_app: StartApp) -> None:
    body = homeowner(start_app, [decision_reply(evidence=[], confidence=0.95)], retries=0).run(
        fixture_text("policy_homeowner.md"), fixture_text("claim_covered.txt")
    )

    assert body["decision"] == "UNCERTAIN"
    assert body["confidence"] <= 0.3  # type: ignore[operator]


def test_a_model_that_keeps_leaving_out_evidence_is_asked_again_then_ends_uncertain(
    start_app: StartApp,
) -> None:
    no_evidence = decision_reply(evidence=[], confidence=0.95)
    flow = homeowner(start_app, [no_evidence] * 3)

    body = flow.run(fixture_text("policy_homeowner.md"), fixture_text("claim_covered.txt"))

    assert body["decision"] == "UNCERTAIN"
    assert "could not be validated" in str(body["notes"]) and "evidence" in str(body["notes"])
    assert len(flow.decide.requests) == 4


def test_a_model_that_fixes_its_evidence_on_the_second_try_gets_its_decision_through(
    start_app: StartApp,
) -> None:
    flow = homeowner(start_app, [decision_reply(evidence=[]), decision_reply()])

    body = flow.run(fixture_text("policy_homeowner.md"), fixture_text("claim_covered.txt"))

    assert body["decision"] == "COVERED"
    assert len(flow.decide.requests) == 3


def test_conflicting_endorsements_without_precedence_are_uncertain(start_app: StartApp) -> None:
    reply = decision_reply(
        decision="COVERED",
        restriction_verdicts=[
            {"clause_id": c, "verdict": "does_not_apply"} for c in ("coverage", "2.1")
        ],
        condition_verdicts=[{"clause_id": c, "verdict": "satisfied"} for c in ("3.1", "3.2")],
        conflicts=[{"clause_ids": ["3.1", "3.2"], "precedence_clause_id": None}],
        deductible_clause_id="deductible",
        evidence=[
            {
                "clause_id": "coverage",
                "quote": "We cover accidental physical damage to the insured boat",
            }
        ],
    )
    flow = Flow(
        start_app,
        [
            conflicting_policy_reply(),
            claim_extraction_reply("Priya Nair", "2 June 2026", None, "$900.00"),
        ],
        [reply],
        selection=selection_reply(["coverage", "deductible", "2.1", "3.1", "3.2"]),
    )

    body = flow.run(
        fixture_text("policy_conflicting_endorsements.md"),
        "Claimant: Priya Nair\nDate of Incident: 2 June 2026\nEstimated Damage: $900.00\n"
        "Description: The hull struck floating debris.",
    )

    assert body["decision"] == "UNCERTAIN"
    assert "precedence" in str(body["notes"])
