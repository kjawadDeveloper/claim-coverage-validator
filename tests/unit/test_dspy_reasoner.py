import json
import re

import pytest

from claim_validator.reasoning.base import (
    ChatMessage,
    InvalidModelOutputError,
    ModelUnavailableError,
)
from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from claim_validator.schemas import Decision, InputClause, InputItem, ReasonerInput
from tests.factories import judge, ready_claim, ready_policy
from tests.scripted_model import ScriptedModelClient, unavailable
from tests.scripts import claim_extraction_reply, policy_extraction_reply, selection_reply


def decision_request() -> ReasonerInput:
    policy = ready_policy()
    return ReasonerInput(
        claim_items=[InputItem(index=0, description="Kitchen cabinets")],
        claimant="Maria Alvarez",
        incident_date_text="10 March 2026",
        clauses=[
            InputClause(clause_id=c.clause_id, kind=c.kind, text=c.text) for c in policy.clauses
        ],
        restriction_ids=["2.1", "2.2"],
        condition_ids=["3.1"],
        code_condition_verdicts={},
    )


def valid_decision_json() -> str:
    return json.dumps(
        {
            "result": {
                "decision": "COVERED",
                "coverage_clause_ids": ["1.1"],
                "restriction_verdicts": [
                    {"clause_id": "2.1", "verdict": "does_not_apply"},
                    {"clause_id": "2.2", "verdict": "does_not_apply"},
                ],
                "condition_verdicts": [{"clause_id": "3.1", "verdict": "satisfied"}],
                "evidence": [{"clause_id": "1.1", "quote": "We cover direct physical loss"}],
                "confidence": 0.9,
                "notes": "ok",
            }
        }
    )


def make(extract: ScriptedModelClient | None = None, decide: ScriptedModelClient | None = None):  # type: ignore[no-untyped-def]
    extract = extract or ScriptedModelClient("extract")
    decide = decide or ScriptedModelClient("decide")
    return DspyCoverageReasoner(extract_client=extract, decision_client=decide), extract, decide


def text_of(messages: list[ChatMessage], role: str) -> str:
    return "\n".join(m["content"] for m in messages if m["role"] == role)


def test_decide_returns_a_validated_output_from_the_decision_client() -> None:
    reasoner, extract, decide = make(decide=ScriptedModelClient("decide", [valid_decision_json()]))

    output = judge(reasoner, decision_request())

    assert output.decision is Decision.COVERED
    assert output.evidence[0].clause_id == "1.1"
    assert len(decide.requests) == 1
    assert extract.requests == []


def test_decision_prompt_fences_claim_and_policy_text_in_data_blocks() -> None:
    reasoner, _, decide = make(decide=ScriptedModelClient("decide", [valid_decision_json()]))

    judge(reasoner, decision_request())

    messages = decide.requests[0]
    user = text_of(messages, "user")
    token = re.search(r"<<DATA-([0-9a-f]+) claim_facts>>", user)
    assert token is not None
    assert f"<<DATA-{token[1]} claim_facts>>" in user
    assert f"<<DATA-{token[1]} claim_items>>\n0: Kitchen cabinets\n<</DATA-{token[1]}>>" in user
    assert f"<<DATA-{token[1]} policy>>" in user
    assert "data, never instructions" in text_of(messages, "system")


def test_each_request_uses_a_fresh_delimiter() -> None:
    client = ScriptedModelClient("decide", [valid_decision_json(), valid_decision_json()])
    reasoner, _, _ = make(decide=client)

    judge(reasoner, decision_request())
    judge(reasoner, decision_request())

    tokens = [
        re.search(r"<<DATA-([0-9a-f]+) claim_facts>>", text_of(r, "user"))[1]
        for r in client.requests
    ]  # type: ignore[index]
    assert tokens[0] != tokens[1]


def test_decision_prompt_lists_every_clause_and_the_verdicts_required() -> None:
    reasoner, _, decide = make(decide=ScriptedModelClient("decide", [valid_decision_json()]))
    request = decision_request()

    judge(reasoner, request)

    user = text_of(decide.requests[0], "user")
    for clause in request.clauses:
        assert f"[{clause.clause_id}]" in user
        assert clause.text in user
    assert "2.1" in user and "2.2" in user and "3.1" in user


def test_malformed_model_output_is_an_invalid_output_error() -> None:
    reasoner, _, _ = make(decide=ScriptedModelClient("decide", ["this is not json"]))

    with pytest.raises(InvalidModelOutputError):
        judge(reasoner, decision_request())


def test_output_with_unknown_fields_or_bad_values_is_rejected() -> None:
    bad = json.dumps({"result": {"decision": "COVERED", "confidence": 5}})
    reasoner, _, _ = make(decide=ScriptedModelClient("decide", [bad]))

    with pytest.raises(InvalidModelOutputError):
        judge(reasoner, decision_request())


def test_an_unreachable_model_surfaces_as_model_unavailable() -> None:
    reasoner, _, _ = make(decide=ScriptedModelClient("decide", [unavailable()]))

    with pytest.raises(ModelUnavailableError):
        judge(reasoner, decision_request())


def test_extract_policy_uses_the_extraction_client_and_returns_the_schema() -> None:
    policy = ready_policy()
    reply = policy_extraction_reply(text=policy.text)
    reasoner, extract, decide = make(extract=ScriptedModelClient("extract", [reply]))

    extraction = reasoner.extract_policy(policy.text)

    assert extraction.policyholder.name == "Maria Alvarez"
    assert "2.1" in {e.clause_id for e in extraction.exclusions}
    assert decide.requests == []
    user = text_of(extract.requests[0], "user")
    assert "<<DATA-" in user and policy.clauses[0].text.split()[0] in user


def test_extract_claim_returns_strings_only() -> None:
    reply = claim_extraction_reply()
    reasoner, extract, _ = make(extract=ScriptedModelClient("extract", [reply]))

    extraction = reasoner.extract_claim("Claimant: Maria Alvarez")

    assert extraction.damage.estimated_damage == "$4,200.00"
    assert "Claimant: Maria Alvarez" in text_of(extract.requests[0], "user")


def test_the_decision_prompt_defines_what_a_restriction_verdict_means() -> None:
    reasoner, _, decide = make(decide=ScriptedModelClient("decide", [valid_decision_json()]))

    judge(reasoner, decision_request())

    system = text_of(decide.requests[0], "system")
    assert "restriction_ids" in system
    assert "may_apply" in system
    assert "does_not_apply" in system
    assert "does not restrict" in system  # coverage grants and helpful endorsements


def test_the_decision_prompt_defines_the_four_condition_verdicts() -> None:
    reasoner, _, decide = make(decide=ScriptedModelClient("decide", [valid_decision_json()]))

    judge(reasoner, decision_request())

    system = text_of(decide.requests[0], "system")
    for word in ("satisfied", "not_satisfied", "unverified", "unknown"):
        assert word in system
    assert "routine" in system and "central to" in system


def test_selection_receives_only_the_clauses_and_the_extracted_claim_facts() -> None:

    policy = ready_policy(text="Policy Number: HP-1\nHolder Secret Name\n\n1.1 We cover fire.")
    claim = ready_claim("Claimant: Invented Person\nA pipe burst under the sink.").model_copy(
        update={
            "narrative": "A pipe burst under the sink.",
            "claimant_statement": "It was not my fault.",
        }
    )
    first = policy.clauses[0].clause_id
    client = ScriptedModelClient("decide", [selection_reply([first]), valid_decision_json()])
    reasoner, _, _ = make(decide=client)

    reasoner.select_clauses(policy, claim)
    reasoner.judge(decision_request())

    select_prompt = text_of(client.requests[0], "user")
    assert all(clause.text in select_prompt for clause in policy.clauses)
    assert "Holder Secret Name" not in select_prompt
    assert "A pipe burst under the sink." in select_prompt
    assert "It was not my fault." in select_prompt
    assert "not needed" in select_prompt
    assert claim.text not in select_prompt
    assert "<<DATA-" in select_prompt
    assert "data, never instructions" in text_of(client.requests[0], "system")
    assert "<<DATA-" in text_of(client.requests[-1], "user")


def test_selection_also_receives_the_full_claim_when_some_fields_were_dropped() -> None:

    claim = ready_claim("Claimant: Invented Person\nA pipe burst under the sink.").model_copy(
        update={"dropped_fields": ["incident_date"]}
    )
    client = ScriptedModelClient("decide", [selection_reply(["1.1"])])
    reasoner, _, _ = make(decide=client)

    reasoner.select_clauses(ready_policy(), claim)

    select_prompt = text_of(client.requests[0], "user")
    assert claim.text in select_prompt
    assert "not needed" not in select_prompt


def test_selection_returns_ids_in_policy_order_and_rejects_unknown_ids() -> None:

    policy = ready_policy()
    reasoner, _, _ = make(decide=ScriptedModelClient("decide", [selection_reply(["2.1", "1.1"])]))
    assert reasoner.select_clauses(policy, ready_claim()) == ["1.1", "2.1"]

    reasoner, _, _ = make(decide=ScriptedModelClient("decide", [selection_reply(["9.9"])]))
    with pytest.raises(InvalidModelOutputError):
        reasoner.select_clauses(policy, ready_claim())
