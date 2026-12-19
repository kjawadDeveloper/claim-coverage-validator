import contextlib
import json
import random
import time
import urllib.error
from collections.abc import Callable
from http.client import HTTPMessage

import pytest

from claim_validator.reasoning.anthropic_client import AnthropicClient
from claim_validator.reasoning.backoff import TransientModelError, retry_call
from claim_validator.reasoning.base import ChatMessage, ModelUnavailableError

MESSAGES: list[ChatMessage] = [{"role": "user", "content": "hello"}]


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body


def install_responses(
    monkeypatch: pytest.MonkeyPatch, responses: list[int | bytes]
) -> tuple[list[object], Callable[[], int]]:
    seen: list[object] = []
    pending = iter(responses)

    def urlopen(request: object, timeout: float) -> FakeResponse:
        seen.append((request, timeout))
        response = next(pending)
        if isinstance(response, int):
            headers = HTTPMessage()
            raise urllib.error.HTTPError(
                "http://anthropic.test/v1/messages", response, "temporary failure", headers, None
            )
        return FakeResponse(response)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)

    def attempts() -> int:
        return len(seen)

    return seen, attempts


def valid_reply() -> bytes:
    return json.dumps({"content": [{"type": "text", "text": "{}"}]}).encode()


def test_retry_call_uses_injected_sleep_rng_and_caps_exponential_delays() -> None:
    attempts = 0
    delays: list[float] = []
    bounds: list[tuple[float, float]] = []

    def operation() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 4:
            raise TransientModelError("temporary failure")
        return "ok"

    def rng(lower: float, upper: float) -> float:
        bounds.append((lower, upper))
        return upper / 2

    result = retry_call(
        operation,
        retries=3,
        base_seconds=2.0,
        max_seconds=3.0,
        sleep=delays.append,
        rng=rng,
    )

    assert result == "ok"
    assert attempts == 4
    assert bounds == [(0.0, 2.0), (0.0, 3.0), (0.0, 3.0)]
    assert delays == [1.0, 1.5, 1.5]


def test_non_transient_model_failure_is_not_retried() -> None:
    attempts = 0

    def operation() -> str:
        nonlocal attempts
        attempts += 1
        raise ModelUnavailableError("not retryable")

    with pytest.raises(ModelUnavailableError, match="not retryable"):
        retry_call(
            operation,
            retries=3,
            base_seconds=0.5,
            max_seconds=8.0,
            sleep=lambda _delay: None,
            rng=lambda _lower, _upper: 0.0,
        )

    assert attempts == 1


def test_transient_http_errors_retry_with_exponential_jitter_and_then_succeed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, attempts = install_responses(monkeypatch, [503, 503, valid_reply()])
    delays: list[float] = []
    monkeypatch.setattr(time, "sleep", delays.append)
    monkeypatch.setattr(random, "uniform", lambda lower, upper: upper)

    client = AnthropicClient("sk-test-not-real", "model", base_url="http://anthropic.test")
    reply: str | None = None
    with contextlib.suppress(ModelUnavailableError):
        reply = client.complete(MESSAGES)

    assert reply == "{}"
    assert attempts() == 3
    assert delays == [0.5, 1.0]
    assert client.backoff_retries == 2


def test_retries_stop_after_the_configured_number_and_surface_model_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, attempts = install_responses(monkeypatch, [503, 503, 503, 503])
    delays: list[float] = []
    monkeypatch.setattr(time, "sleep", delays.append)
    monkeypatch.setattr(random, "uniform", lambda lower, upper: upper)

    with pytest.raises(ModelUnavailableError):
        AnthropicClient("sk-test-not-real", "model", base_url="http://anthropic.test").complete(
            MESSAGES
        )

    assert attempts() == 4
    assert delays == [0.5, 1.0, 2.0]


def test_a_missing_model_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    _, attempts = install_responses(monkeypatch, [404, 200])
    delays: list[float] = []
    monkeypatch.setattr(time, "sleep", delays.append)

    with pytest.raises(ModelUnavailableError, match="not available"):
        AnthropicClient("sk-test-not-real", "model", base_url="http://anthropic.test").complete(
            MESSAGES
        )

    assert attempts() == 1
    assert delays == []


def test_empty_reply_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    _, attempts = install_responses(monkeypatch, [b"", valid_reply()])
    delays: list[float] = []
    monkeypatch.setattr(time, "sleep", delays.append)
    monkeypatch.setattr(random, "uniform", lambda lower, upper: upper)

    reply: str | None = None
    with contextlib.suppress(ModelUnavailableError):
        reply = AnthropicClient(
            "sk-test-not-real", "model", base_url="http://anthropic.test"
        ).complete(MESSAGES)

    assert reply == "{}"
    assert attempts() == 2
    assert delays == [0.5]
