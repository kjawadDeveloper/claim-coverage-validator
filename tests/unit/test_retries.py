import json

import pytest

from claim_validator.reasoning.base import InvalidModelOutputError, ModelUnavailableError
from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from claim_validator.schemas import ConditionVerdict
from tests.factories import judge
from tests.scripted_model import ScriptedModelClient, unavailable
from tests.unit.test_dspy_reasoner import decision_request, text_of, valid_decision_json


def reasoner(decide: ScriptedModelClient, retries: int) -> DspyCoverageReasoner:
    return DspyCoverageReasoner(ScriptedModelClient("extract"), decide, max_retries=retries)


@pytest.mark.parametrize("retries", [0, 1, 2])
def test_a_model_that_never_answers_validly_is_called_retries_plus_one_times(
    retries: int,
) -> None:
    client = ScriptedModelClient("decide", ["nope"] * 5)

    with pytest.raises(InvalidModelOutputError, match=f"{retries + 1} attempt"):
        judge(reasoner(client, retries), decision_request())

    assert len(client.requests) == retries + 1


def test_a_valid_answer_on_a_retry_is_accepted() -> None:
    client = ScriptedModelClient("decide", ["nope", valid_decision_json()])

    output = judge(reasoner(client, 2), decision_request())

    assert output.evidence
    assert len(client.requests) == 2


def test_the_retry_tells_the_model_what_was_wrong_but_the_first_attempt_does_not() -> None:
    client = ScriptedModelClient("decide", ["nope", valid_decision_json()])

    judge(reasoner(client, 2), decision_request())

    first, second = (text_of(r, "user") for r in client.requests)
    assert "rejected" not in first
    assert "rejected" in second


def test_an_unreachable_model_is_never_retried() -> None:
    client = ScriptedModelClient("decide", [unavailable(), valid_decision_json()])

    with pytest.raises(ModelUnavailableError):
        judge(reasoner(client, 2), decision_request())

    assert len(client.requests) == 1


def test_a_reply_that_skips_a_required_verdict_is_retried_with_the_missing_id_named() -> None:

    incomplete = json.loads(valid_decision_json())
    incomplete["result"]["restriction_verdicts"] = [
        {"clause_id": "2.1", "verdict": "does_not_apply"}
    ]  # 2.2 is missing, and condition 3.1 has no verdict
    incomplete["result"]["condition_verdicts"] = []
    complete = json.loads(valid_decision_json())
    complete["result"]["restriction_verdicts"] = [
        {"clause_id": "2.1", "verdict": "does_not_apply"},
        {"clause_id": "2.2", "verdict": "does_not_apply"},
    ]
    complete["result"]["condition_verdicts"] = [{"clause_id": "3.1", "verdict": "satisfied"}]
    client = ScriptedModelClient("decide", [json.dumps(incomplete), json.dumps(complete)])

    output = judge(reasoner(client, 2), decision_request())

    assert {v.clause_id for v in output.restriction_verdicts} == {"2.1", "2.2"}
    assert len(client.requests) == 2
    retry_prompt = text_of(client.requests[1], "user")
    assert "rejected" in retry_prompt
    assert "2.2" in retry_prompt and "3.1" in retry_prompt


def test_code_decided_conditions_do_not_need_a_model_verdict() -> None:

    request = decision_request().model_copy(
        update={"code_condition_verdicts": {"3.1": ConditionVerdict.SATISFIED}}
    )
    reply = json.loads(valid_decision_json())
    reply["result"]["condition_verdicts"] = []
    client = ScriptedModelClient("decide", [json.dumps(reply)])

    judge(reasoner(client, 2), request)

    assert len(client.requests) == 1


def test_a_reply_that_never_becomes_complete_ends_as_invalid_output() -> None:

    incomplete = json.loads(valid_decision_json())
    incomplete["result"]["restriction_verdicts"] = []
    incomplete["result"]["condition_verdicts"] = []
    client = ScriptedModelClient("decide", [json.dumps(incomplete)] * 3)

    with pytest.raises(InvalidModelOutputError, match="verdict"):
        judge(reasoner(client, 2), decision_request())

    assert len(client.requests) == 3


def decision_with(**changes: object) -> str:

    data = json.loads(valid_decision_json())
    data["result"].update(changes)
    return json.dumps(data)


def test_a_decision_with_no_evidence_is_sent_back_and_accepted_once_it_quotes_the_policy() -> None:
    client = ScriptedModelClient("decide", [decision_with(evidence=[]), valid_decision_json()])

    output = judge(reasoner(client, 2), decision_request())

    assert output.evidence
    assert len(client.requests) == 2
    retry_prompt = text_of(client.requests[1], "user")
    assert "rejected" in retry_prompt and "evidence" in retry_prompt


def test_a_quote_that_is_not_in_the_named_clause_is_sent_back_naming_the_clause() -> None:
    wrong = decision_with(evidence=[{"clause_id": "1.1", "quote": "We pay for everything."}])
    client = ScriptedModelClient("decide", [wrong, valid_decision_json()])

    judge(reasoner(client, 2), decision_request())

    assert len(client.requests) == 2
    assert "1.1" in text_of(client.requests[1], "user")


def test_an_uncertain_decision_needs_no_evidence_and_is_not_retried() -> None:
    uncertain = decision_with(decision="UNCERTAIN", evidence=[], notes="The cause is unknown.")
    client = ScriptedModelClient("decide", [uncertain])

    output = judge(reasoner(client, 2), decision_request())

    assert output.decision.value == "UNCERTAIN"
    assert len(client.requests) == 1


def test_the_prompt_requires_evidence_for_every_decision_except_uncertain() -> None:
    client = ScriptedModelClient("decide", [valid_decision_json()])

    judge(reasoner(client, 0), decision_request())

    system = text_of(client.requests[0], "system")
    assert "Required for every decision except UNCERTAIN" in system
