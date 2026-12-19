import json
from decimal import Decimal

from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.conftest import StartApp, fixture_text
from tests.http_client import Client
from tests.scripted_model import ScriptedModelClient
from tests.scripts import (
    claim_extraction_reply,
    decision_reply,
    policy_extraction_reply,
    with_selection,
)

RESTRICTIONS_DEFAULT = [
    {"clause_id": c, "verdict": "does_not_apply"} for c in ("coverage", "2.1", "2.2", "2.3")
]


def partial_claim_reply() -> str:
    reply = json.loads(
        claim_extraction_reply("Maria Alvarez", "22 July 2026", "24 July 2026", "$12,000.00")
    )
    reply["result"]["damage"]["items"] = [
        {"description": "Sofa and armchairs", "amount": "$3,000.00"},
        {"description": "Television and audio equipment", "amount": "$9,000.00"},
    ]
    return json.dumps(reply)


def verdicts(**changes: str) -> list[dict[str, str]]:
    return [
        {"clause_id": v["clause_id"], "verdict": changes.get(v["clause_id"], v["verdict"])}
        for v in RESTRICTIONS_DEFAULT
    ]


class Flow:
    def __init__(self, start_app: StartApp, extract: list[str], decide: list[str], **env: str):
        self.extract = ScriptedModelClient("extract", extract)
        self.decide = ScriptedModelClient("decide", with_selection(decide) if decide else [])
        self.app = start_app(DspyCoverageReasoner(self.extract, self.decide), **env)
        self.client: Client = self.app.client

    def run(self, policy_text: str, claim_text: str) -> dict[str, object]:
        policy = self.client.post_text("/policies", policy_text, "text/markdown").json()
        claim = self.client.post_text("/claims", claim_text).json()
        reply = self.client.post_json(
            "/validate", {"claim_id": claim["claim_id"], "policy_id": policy["policy_id"]}
        )
        assert reply.status == 200
        return reply.json()


def user_prompt(client: ScriptedModelClient) -> str:
    return "\n".join(m["content"] for m in client.requests[-1] if m["role"] == "user")


def test_a_claim_blocked_by_an_exclusion_is_not_covered_with_the_exclusion_quoted(
    start_app: StartApp,
) -> None:
    reply = decision_reply(
        decision="NOT_COVERED",
        restriction_verdicts=verdicts(**{"2.1": "applies"}),
        evidence=[{"clause_id": "2.1", "quote": "We do not cover loss caused by flood"}],
    )
    flow = Flow(
        start_app,
        [
            policy_extraction_reply(),
            claim_extraction_reply("Maria Alvarez", "18 June 2026", "20 June 2026", "$6,000.00"),
        ],
        [reply],
    )

    body = flow.run(fixture_text("policy_homeowner.md"), fixture_text("claim_excluded.txt"))

    assert body["decision"] == "NOT_COVERED"
    assert body["deductible"] is None and body["payable_amount"] is None
    assert body["applicable_exclusions"] == [{"clause_id": "2.1", "verdict": "applies"}]
    assert "flood" in body["evidence"][0]["quote"]  # type: ignore[index]


def test_every_exclusion_condition_and_endorsement_reaches_the_decision_prompt(
    start_app: StartApp,
) -> None:
    reply = decision_reply(
        decision="NOT_COVERED",
        restriction_verdicts=verdicts(**{"2.2": "applies"}),
        evidence=[{"clause_id": "2.2", "quote": "We do not cover loss caused by wear and tear"}],
    )
    flow = Flow(start_app, [policy_extraction_reply(), claim_extraction_reply()], [reply])

    flow.run(
        fixture_text("policy_homeowner.md"),
        "Claimant: Maria Alvarez\nDate of Incident: 10 March 2026\n"
        "Description: Mold grew behind the wardrobe after a slow leak.\n"
        "Estimated Damage: $900",
    )

    prompt = user_prompt(flow.decide)
    for needle in ("[coverage]", "[2.1]", "[2.2]", "[2.3]", "[3.1]", "[3.2]", "business purposes"):
        assert needle in prompt


def test_an_inline_exception_inside_a_coverage_clause_is_still_considered(
    start_app: StartApp,
) -> None:
    reply = decision_reply(
        decision="NOT_COVERED",
        restriction_verdicts=verdicts(**{"coverage": "applies"}),
        evidence=[
            {
                "clause_id": "coverage",
                "quote": "unless the dwelling has been vacant for more than 60 days",
            }
        ],
    )
    flow = Flow(start_app, [policy_extraction_reply(), claim_extraction_reply()], [reply])

    body = flow.run(fixture_text("policy_homeowner.md"), fixture_text("claim_covered.txt"))

    assert body["decision"] == "NOT_COVERED"
    assert body["applicable_exclusions"] == [{"clause_id": "coverage", "verdict": "applies"}]


def test_partial_states_covered_excluded_and_payable_amounts_that_add_up(
    start_app: StartApp,
) -> None:
    reply = decision_reply(
        decision="PARTIAL",
        excluded_item_indexes=[0],
    )
    flow = Flow(
        start_app,
        [
            policy_extraction_reply(),
            partial_claim_reply(),
        ],
        [reply],
    )

    body = flow.run(fixture_text("policy_homeowner.md"), fixture_text("claim_partial.txt"))

    assert body["decision"] == "PARTIAL"
    covered, excluded = Decimal(str(body["covered_amount"])), Decimal(str(body["excluded_amount"]))
    assert (covered, excluded) == (Decimal("9000"), Decimal("3000"))
    assert covered + excluded == Decimal("12000")
    assert Decimal(str(body["deductible"])) == Decimal("500")
    assert Decimal(str(body["payable_amount"])) == Decimal("8500")


def test_a_claim_without_an_amount_cannot_be_partial(start_app: StartApp) -> None:
    reply = decision_reply(
        decision="PARTIAL",
        excluded_item_indexes=[0],
    )
    flow = Flow(
        start_app,
        [
            policy_extraction_reply(),
            claim_extraction_reply(
                incident_date="14 August 2026", reported_date="15 August 2026", amount=None
            ),
        ],
        [reply],
    )

    body = flow.run(fixture_text("policy_homeowner.md"), fixture_text("claim_no_amount.txt"))

    assert body["decision"] == "UNCERTAIN"
    assert "cannot compute" in str(body["notes"])
    assert body["covered_amount"] is None


def test_a_missing_exclusion_verdict_is_uncertain(start_app: StartApp) -> None:
    incomplete = decision_reply(restriction_verdicts=verdicts()[:-1])
    flow = Flow(start_app, [policy_extraction_reply(), claim_extraction_reply()], [incomplete])

    body = flow.run(fixture_text("policy_homeowner.md"), fixture_text("claim_covered.txt"))

    assert body["decision"] == "UNCERTAIN"
    assert "2.3" in str(body["notes"])
