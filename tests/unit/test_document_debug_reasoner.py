import json
import logging

import pytest

from claim_validator.logging_setup import document_debug_context
from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.scripted_model import ScriptedModelClient
from tests.scripts import claim_extraction_reply


def policy_reply(second: str) -> str:
    return json.dumps(
        {
            "result": {
                "coverage": "Policy information.",
                "special_conditions": [
                    {"clause_id": "S1", "text": second, "effect": "other"},
                ],
            }
        }
    )


def test_policy_attempts_log_each_proposed_extraction(
    caplog: pytest.LogCaptureFixture,
) -> None:
    policy = "Policy information.\nThe waiver applies if the holder is eligible."
    extract = ScriptedModelClient(
        "extract",
        [
            policy_reply("invented text"),
            policy_reply("The waiver applies if the holder is eligible."),
        ],
    )
    reasoner = DspyCoverageReasoner(extract, ScriptedModelClient("decide"), max_retries=1)
    with (
        caplog.at_level(logging.INFO, logger="claim_validator"),
        document_debug_context(True, "policy", "pol_synthetic"),
    ):
        reasoner.extract_policy(policy)
    events = [r.fields for r in caplog.records if r.getMessage() == "extraction_proposed"]  # type: ignore[attr-defined]
    assert [event["attempt"] for event in events] == [1, 2]
    assert all(event["document_id"] == "pol_synthetic" for event in events)
    assert events[0]["data"]["special_conditions"][0]["text"] == "invented text"
    assert events[1]["data"]["special_conditions"][0]["text"] == policy.splitlines()[1]


def test_claim_attempt_is_visible_only_when_enabled(caplog: pytest.LogCaptureFixture) -> None:
    reasoner = DspyCoverageReasoner(
        ScriptedModelClient("extract", [claim_extraction_reply(), claim_extraction_reply()]),
        ScriptedModelClient("decide"),
    )
    with caplog.at_level(logging.INFO, logger="claim_validator"):
        with document_debug_context(False, "claim", "clm_hidden"):
            reasoner.extract_claim("Synthetic claim")
        with document_debug_context(True, "claim", "clm_visible"):
            reasoner.extract_claim("Synthetic claim")
    events = [r.fields for r in caplog.records if r.getMessage() == "extraction_proposed"]  # type: ignore[attr-defined]
    assert len(events) == 1
    assert events[0]["document_id"] == "clm_visible"
    assert events[0]["data"]["identification"]["policy_holder"] == "Maria Alvarez"
