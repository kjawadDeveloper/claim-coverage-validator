import json
import logging

import pytest

from claim_validator.reasoning.base import InvalidModelOutputError
from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.factories import judge
from tests.scripted_model import ScriptedModelClient
from tests.scripts import claim_extraction_reply
from tests.unit.test_dspy_reasoner import decision_request, valid_decision_json


def model_call_records(caplog: pytest.LogCaptureFixture) -> list[dict[str, object]]:
    return [
        r.fields  # type: ignore[attr-defined]
        for r in caplog.records
        if r.getMessage() == "model_call"
    ]


def test_each_model_call_logs_role_latency_and_outcome_without_document_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    reasoner = DspyCoverageReasoner(
        ScriptedModelClient("extract", [claim_extraction_reply(), "not json"]),
        ScriptedModelClient("decide", [valid_decision_json()]),
    )
    secret = "Claimant: Maria Alvarez"

    with caplog.at_level(logging.INFO, logger="claim_validator"):
        reasoner.extract_claim(secret)
        judge(reasoner, decision_request())
        with pytest.raises(InvalidModelOutputError):
            reasoner.extract_claim(secret)

    records = model_call_records(caplog)
    assert [(r["role"], r["outcome"]) for r in records] == [
        ("extract_claim", "ok"),
        ("decide", "ok"),
        ("extract_claim", "invalid_output"),
    ]
    assert all(isinstance(r["latency_ms"], float) for r in records)
    assert secret not in json.dumps(records, default=str)
    assert "A pipe burst" not in json.dumps(records, default=str)
