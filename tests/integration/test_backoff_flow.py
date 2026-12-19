import json
import random
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from claim_validator.reasoning.anthropic_client import AnthropicClient
from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.conftest import StartApp, fixture_text
from tests.scripts import (
    claim_extraction_reply,
    decision_reply,
    policy_extraction_reply,
    with_selection,
)

POLICY = fixture_text("policy_homeowner.md")
CLAIM = fixture_text("claim_covered.txt")


class StubAnthropic:
    def __init__(self, replies: dict[str, list[tuple[int, str]]]) -> None:
        self.replies = {model: list(queue) for model, queue in replies.items()}
        self.seen: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers["Content-Length"])
                body = json.loads(self.rfile.read(length))
                model = body["model"]
                outer.seen.append(model)
                status, content = outer.replies.get(model, [(200, "{}")]).pop(0)
                response = json.dumps({"content": [{"type": "text", "text": content}]}).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(response)

            def log_message(self, *_args: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


StubFactory = Callable[[dict[str, list[tuple[int, str]]]], StubAnthropic]


@pytest.fixture
def stub_anthropic() -> Iterator[StubFactory]:
    instances: list[StubAnthropic] = []

    def create(replies: dict[str, list[tuple[int, str]]]) -> StubAnthropic:
        instance = StubAnthropic(replies)
        instances.append(instance)
        return instance

    yield create
    for instance in instances:
        instance.stop()


def start_reasoned_app(start_app: StartApp, base_url: str):
    def client(model: str) -> AnthropicClient:
        return AnthropicClient(
            "sk-test-not-real",
            model,
            base_url=base_url,
            transient_retries=2,
            backoff_base_seconds=0.5,
            backoff_max_seconds=8.0,
        )

    return start_app(DspyCoverageReasoner(client("extract"), client("decision"), max_retries=0))


def test_transient_failures_are_retried_through_ingestion_and_validation(
    start_app: StartApp,
    stub_anthropic: StubFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = stub_anthropic(
        {
            "extract": [
                (503, "busy"),
                (503, "busy"),
                (200, policy_extraction_reply()),
                (200, claim_extraction_reply()),
            ],
            "decision": [(200, r) for r in with_selection([decision_reply()])],
        }
    )
    app = start_reasoned_app(start_app, server.url)
    delays: list[float] = []
    monkeypatch.setattr(time, "sleep", delays.append)
    monkeypatch.setattr(random, "uniform", lambda _lower, upper: upper)

    policy = app.client.post_text("/policies", POLICY, "text/markdown")
    assert policy.json()["extraction_status"] == "ready"
    assert server.seen.count("extract") == 3
    claim = app.client.post_text("/claims", CLAIM)
    result = app.client.post_json(
        "/validate", {"policy_id": policy.json()["policy_id"], "claim_id": claim.json()["claim_id"]}
    )

    assert policy.status == claim.status == 201
    assert result.status == 200 and result.json()["decision"] == "COVERED"
    assert server.seen.count("extract") == 4
    assert server.seen.count("decision") == 2  # the selection, then the judgment
    assert delays == [0.5, 1.0]


def test_exhausted_transient_failures_leave_documents_pending_and_validation_unavailable(
    start_app: StartApp,
    stub_anthropic: StubFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = stub_anthropic({"extract": [(503, "busy")] * 9, "decision": []})
    app = start_reasoned_app(start_app, server.url)
    monkeypatch.setattr(time, "sleep", lambda _delay: None)

    policy = app.client.post_text("/policies", POLICY, "text/markdown")
    claim = app.client.post_text("/claims", CLAIM)
    validation = app.client.post_json(
        "/validate", {"policy_id": policy.json()["policy_id"], "claim_id": claim.json()["claim_id"]}
    )

    assert policy.status == claim.status == 201
    assert policy.json()["extraction_status"] == claim.json()["extraction_status"] == "pending"
    assert validation.status == 503
    assert validation.json()["error"]["code"] == "model_unavailable"
    assert server.seen.count("extract") == 9
    assert server.seen.count("decision") == 0


def test_a_missing_model_fails_immediately_in_the_ingestion_flow(
    start_app: StartApp, stub_anthropic: StubFactory
) -> None:
    server = stub_anthropic({"extract": [(404, "model not found")]})
    app = start_reasoned_app(start_app, server.url)

    policy = app.client.post_text("/policies", POLICY, "text/markdown")

    assert policy.status == 201
    assert policy.json()["extraction_status"] == "pending"
    assert server.seen == ["extract"]
