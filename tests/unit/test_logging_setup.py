import json
import logging

from claim_validator.logging_setup import JsonFormatter, log_event


def test_log_event_emits_one_json_object_with_the_given_fields() -> None:
    record = logging.LogRecord("claim_validator", logging.INFO, "f.py", 1, "model_call", None, None)
    record.fields = {"role": "decide", "attempt": 1, "latency_ms": 12.5}

    payload = json.loads(JsonFormatter().format(record))

    assert payload["event"] == "model_call"
    assert payload["level"] == "INFO"
    assert payload["role"] == "decide"
    assert payload["attempt"] == 1


def test_log_event_attaches_fields_to_the_record(caplog: object) -> None:
    logger = logging.getLogger("claim_validator.test")
    handler = logging.Handler()
    seen: list[logging.LogRecord] = []
    handler.emit = seen.append  # type: ignore[method-assign]
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    log_event(logger, "extraction_done", status="ready")

    assert seen[0].getMessage() == "extraction_done"
    assert seen[0].fields == {"status": "ready"}  # type: ignore[attr-defined]
