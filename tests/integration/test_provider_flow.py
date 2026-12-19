import json
import logging
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from claim_validator.reasoning.anthropic_client import AnthropicClient
from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.conftest import StartApp, fixture_text
from tests.scripts import claim_extraction_reply, policy_extraction_reply

API_KEY = "sk-test-not-real"
POLICY = fixture_text("policy_homeowner.md")
CLAIM = fixture_text("claim_covered.txt")


class StubAnthropic:
    def __init__(self, replies: list[tuple[int, bytes]]) -> None:
        self.replies = list(replies)
        self.seen: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers["Content-Length"])
                body = json.loads(self.rfile.read(length))
                outer.seen.append(body["model"])
                status, content = outer.replies.pop(0)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *_args: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @staticmethod
    def reply(content: str) -> bytes:
        return json.dumps({"content": [{"type": "text", "text": content}]}).encode()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


StubAnthropicFactory = Callable[[list[tuple[int, bytes]]], StubAnthropic]


@pytest.fixture
def stub_anthropic() -> Iterator[StubAnthropicFactory]:
    instances: list[StubAnthropic] = []

    def create(replies: list[tuple[int, bytes]]) -> StubAnthropic:
        instance = StubAnthropic(replies)
        instances.append(instance)
        return instance

    yield create
    for instance in instances:
        instance.stop()


def reasoner(
    api_key: str | None, base_url: str = "https://api.anthropic.com"
) -> DspyCoverageReasoner:
    return DspyCoverageReasoner(
        AnthropicClient(
            api_key=api_key,
            model="claude-test-extract",
            base_url=base_url,
            transient_retries=0,
        ),
        AnthropicClient(
            api_key=api_key,
            model="claude-test-decision",
            base_url=base_url,
            transient_retries=0,
        ),
        max_retries=0,
    )


def test_missing_key_keeps_ingestion_pending_and_validation_unavailable(
    start_app: StartApp,
) -> None:
    app = start_app(reasoner(None))

    policy = app.client.post_text("/policies", POLICY, "text/markdown")
    claim = app.client.post_text("/claims", CLAIM)
    validation = app.client.post_json(
        "/validate", {"policy_id": policy.json()["policy_id"], "claim_id": claim.json()["claim_id"]}
    )

    assert policy.status == claim.status == 201
    assert policy.json()["extraction_status"] == claim.json()["extraction_status"] == "pending"
    assert policy.json()["model_status"] == claim.json()["model_status"] == "model_unavailable"
    assert validation.status == 503
    assert validation.json()["error"]["code"] == "model_unavailable"
    assert "decision" not in validation.json()


def test_rejected_key_is_not_returned_or_logged(
    start_app: StartApp, stub_anthropic: StubAnthropicFactory, caplog: pytest.LogCaptureFixture
) -> None:
    server = stub_anthropic([(401, b'{"error":{"type":"authentication_error"}}')] * 3)
    app = start_app(reasoner(API_KEY, server.url))
    caplog.set_level(logging.INFO)

    policy = app.client.post_text("/policies", POLICY, "text/markdown")
    claim = app.client.post_text("/claims", CLAIM)
    validation = app.client.post_json(
        "/validate", {"policy_id": policy.json()["policy_id"], "claim_id": claim.json()["claim_id"]}
    )

    assert policy.json()["model_status"] == claim.json()["model_status"] == "model_unavailable"
    assert validation.status == 503
    assert validation.json()["error"]["code"] == "model_unavailable"
    assert (
        API_KEY
        not in policy.body.decode() + claim.body.decode() + validation.body.decode() + caplog.text
    )
    assert server.seen == ["claude-test-extract"] * 3


def test_anthropic_context_limit_returns_uncertain_without_retry_or_truncation(
    start_app: StartApp, stub_anthropic: StubAnthropicFactory
) -> None:
    server = stub_anthropic(
        [
            (200, StubAnthropic.reply(policy_extraction_reply())),
            (200, StubAnthropic.reply(claim_extraction_reply())),
            (
                400,
                b'{"error":{"type":"invalid_request_error","message":"prompt is too long"}}',
            ),
        ]
    )
    app = start_app(reasoner(API_KEY, server.url))

    policy = app.client.post_text("/policies", POLICY, "text/markdown")
    claim = app.client.post_text("/claims", CLAIM)
    validation = app.client.post_json(
        "/validate", {"policy_id": policy.json()["policy_id"], "claim_id": claim.json()["claim_id"]}
    )

    assert policy.status == claim.status == 201
    assert validation.status == 200
    assert validation.json()["decision"] == "UNCERTAIN"
    assert "context limit" in validation.json()["notes"].lower()
    assert server.seen == ["claude-test-extract", "claude-test-extract", "claude-test-decision"]
