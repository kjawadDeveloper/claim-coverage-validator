import importlib
import importlib.util
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from claim_validator.config import DEFAULT_ANTHROPIC_MODEL
from claim_validator.reasoning.base import ChatMessage, ModelUnavailableError

API_KEY = "sk-test-not-real"
MESSAGES: list[ChatMessage] = [
    {"role": "system", "content": "Return JSON."},
    {"role": "user", "content": "hello"},
]


def anthropic_client_type() -> Any:
    spec = importlib.util.find_spec("claim_validator.reasoning.anthropic_client")
    assert spec is not None, "Anthropic client module is not implemented"
    module = importlib.import_module("claim_validator.reasoning.anthropic_client")
    return module.AnthropicClient


class FakeAnthropic:
    def __init__(self, replies: list[tuple[int, bytes, str | None]] | None = None) -> None:
        self.replies = list(replies or [(200, self.success_body(), None)])
        self.requests: list[dict[str, Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers["Content-Length"])
                outer.requests.append(
                    {
                        "path": self.path,
                        "headers": {key.lower(): value for key, value in self.headers.items()},
                        "body": json.loads(self.rfile.read(length)),
                    }
                )
                status, body, retry_after = outer.replies.pop(0)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                if retry_after is not None:
                    self.send_header("Retry-After", retry_after)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @staticmethod
    def success_body() -> bytes:
        return json.dumps(
            {"content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn"}
        ).encode()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def anthropic() -> Iterator[FakeAnthropic]:
    server = FakeAnthropic()
    yield server
    server.stop()


def make_client(server: FakeAnthropic, **overrides: object) -> Any:
    options: dict[str, object] = {
        "api_key": API_KEY,
        "model": "claude-test-model",
        "base_url": server.url,
        "max_tokens": 37,
        "transient_retries": 2,
        "sleep": lambda _delay: None,
        "rng": lambda _lower, _upper: 0.0,
    }
    options.update(overrides)
    return anthropic_client_type()(**options)


def test_messages_request_sends_system_separately_and_returns_text(
    anthropic: FakeAnthropic,
) -> None:
    client = make_client(anthropic)

    assert client.complete(MESSAGES) == "{}"

    request = anthropic.requests[0]
    assert request["path"] == "/v1/messages"
    assert request["headers"]["x-api-key"] == API_KEY
    assert request["headers"]["anthropic-version"] == "2023-06-01"
    assert request["body"] == {
        "model": "claude-test-model",
        "max_tokens": 37,
        "temperature": 0,
        "system": "Return JSON.",
        "messages": [{"role": "user", "content": "hello"}],
    }


def test_default_sonnet_55_request_omits_unsupported_temperature(anthropic: FakeAnthropic) -> None:

    client = make_client(anthropic, model=DEFAULT_ANTHROPIC_MODEL)

    assert client.complete(MESSAGES) == "{}"
    assert anthropic.requests[0]["body"]["model"] == "claude-sonnet-5-5"
    assert "temperature" not in anthropic.requests[0]["body"]


def test_rejected_key_is_unavailable_without_leaking_the_key(anthropic: FakeAnthropic) -> None:
    anthropic.replies = [(401, b'{"error":{"type":"authentication_error"}}', None)]
    client = make_client(anthropic)

    with pytest.raises(ModelUnavailableError) as error:
        client.complete(MESSAGES)

    assert API_KEY not in str(error.value)
    assert len(anthropic.requests) == 1


@pytest.mark.parametrize("status", [429, 529, 503])
def test_transient_anthropic_failures_retry_and_honor_retry_after(
    status: int, anthropic: FakeAnthropic
) -> None:
    anthropic.replies = [
        (status, b'{"error":{"type":"overloaded_error"}}', "2"),
        (200, FakeAnthropic.success_body(), None),
    ]
    delays: list[float] = []
    client = make_client(anthropic, sleep=delays.append)

    assert client.complete(MESSAGES) == "{}"
    assert len(anthropic.requests) == 2
    assert delays == [2.0]


def test_missing_model_is_not_retried(anthropic: FakeAnthropic) -> None:
    anthropic.replies = [(404, b'{"error":{"type":"not_found_error"}}', None)]
    client = make_client(anthropic)

    with pytest.raises(ModelUnavailableError):
        client.complete(MESSAGES)

    assert len(anthropic.requests) == 1


def test_provider_context_limit_is_a_distinct_non_retryable_error(anthropic: FakeAnthropic) -> None:
    anthropic.replies = [
        (
            400,
            b'{"error":{"type":"invalid_request_error","message":"prompt is too long"}}',
            None,
        )
    ]
    client = make_client(anthropic)

    with pytest.raises(ModelUnavailableError, match="context limit"):
        client.complete(MESSAGES)

    assert len(anthropic.requests) == 1


def test_a_model_that_rejects_temperature_is_retried_once_without_it(
    anthropic: FakeAnthropic,
) -> None:
    anthropic.replies = [
        (
            400,
            b'{"error":{"type":"invalid_request_error","message":"temperature is not supported"}}',
            None,
        ),
        (200, FakeAnthropic.success_body(), None),
        (200, FakeAnthropic.success_body(), None),
    ]
    client = make_client(anthropic, model="claude-future-model")

    assert client.complete(MESSAGES) == "{}"
    assert client.complete(MESSAGES) == "{}"

    bodies = [request["body"] for request in anthropic.requests]
    assert "temperature" in bodies[0]
    assert "temperature" not in bodies[1] and "temperature" not in bodies[2]


def test_an_unexplained_bad_request_shows_the_providers_reason(anthropic: FakeAnthropic) -> None:
    anthropic.replies = [
        (
            400,
            b'{"error":{"type":"invalid_request_error","message":"max_tokens is too large"}}',
            None,
        )
    ]
    client = make_client(anthropic)

    with pytest.raises(ModelUnavailableError, match="max_tokens is too large"):
        client.complete(MESSAGES)
