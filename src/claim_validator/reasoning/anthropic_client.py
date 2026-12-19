import json
import random
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from typing import Any

from claim_validator.reasoning.backoff import TransientModelError, parse_retry_after, retry_call
from claim_validator.reasoning.base import (
    ChatMessage,
    ModelContextLimitError,
    ModelUnavailableError,
)

DEFAULT_API_BASE_URL = "https://api.anthropic.com"
DEFAULT_API_VERSION = "2023-06-01"
DEFAULT_MAX_OUTPUT_TOKENS = 4096


class _SamplingRejected(ModelUnavailableError):
    """The model refused temperature, top_p or top_k; the request is repeated without them."""


def _mentions_sampling(message: str) -> bool:
    normalized = message.lower()
    return any(word in normalized for word in ("temperature", "top_p", "top_k"))


class AnthropicClient:
    """Calls Anthropic's Messages API using only the Python standard library."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        base_url: str = DEFAULT_API_BASE_URL,
        api_version: str = DEFAULT_API_VERSION,
        max_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
        timeout: float = 300.0,
        transient_retries: int = 3,
        backoff_base_seconds: float = 0.5,
        backoff_max_seconds: float = 8.0,
        sleep: Callable[[float], None] | None = None,
        rng: Callable[[float, float], float] | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._api_version = api_version
        self._max_tokens = max_tokens
        self._timeout = timeout
        self._transient_retries = transient_retries
        self._backoff_base_seconds = backoff_base_seconds
        self._backoff_max_seconds = backoff_max_seconds
        self._sleep = sleep
        self._rng = rng
        self._backoff_retries = 0
        self._send_sampling = model != "claude-sonnet-5-5"

    @property
    def backoff_retries(self) -> int:
        return self._backoff_retries

    def complete(self, messages: Sequence[ChatMessage]) -> str:
        if self._api_key is None or not self._api_key.strip():
            raise ModelUnavailableError("ANTHROPIC_API_KEY is required for the selected provider.")
        return retry_call(
            lambda: self._complete_once(messages),
            retries=self._transient_retries,
            base_seconds=self._backoff_base_seconds,
            max_seconds=self._backoff_max_seconds,
            sleep=self._sleep or time.sleep,
            rng=self._rng or random.uniform,
            on_retry=self._record_retry,
        )

    def _record_retry(self, _delay: float) -> None:
        self._backoff_retries += 1

    def _complete_once(self, messages: Sequence[ChatMessage]) -> str:
        system = "\n\n".join(
            message["content"] for message in messages if message["role"] == "system"
        )
        conversation = [message for message in messages if message["role"] != "system"]
        try:
            return self._post(self._payload(system, conversation))
        except _SamplingRejected:
            self._send_sampling = False
            return self._post(self._payload(system, conversation))

    def _payload(self, system: str, conversation: list[ChatMessage]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "messages": conversation,
        }
        # Some models (for example Sonnet 5.5) reject temperature, top_p and top_k.
        if self._send_sampling:
            payload["temperature"] = 0
        if system:
            payload["system"] = system
        return payload

    def _post(self, payload: dict[str, Any]) -> str:
        request = urllib.request.Request(
            f"{self._base_url}/v1/messages",
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                "x-api-key": self._api_key or "",
                "anthropic-version": self._api_version,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                body = response.read()
        except urllib.error.HTTPError as error:
            raise self._http_problem(error, "temperature" in payload) from error
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
            raise TransientModelError("Cannot reach the Anthropic API.") from error
        return self._content(body)

    def _http_problem(
        self, error: urllib.error.HTTPError, sent_sampling: bool = False
    ) -> ModelUnavailableError:
        if error.code in (401, 403):
            return ModelUnavailableError(f"Anthropic rejected the API key (HTTP {error.code}).")
        if error.code == 404:
            return ModelUnavailableError(f"Anthropic model {self._model!r} is not available.")
        reason = self._error_message(error) if error.code == 400 else ""
        if error.code == 400 and self._is_context_limit(reason):
            return ModelContextLimitError("Anthropic model context limit exceeded.")
        if error.code == 400 and sent_sampling and _mentions_sampling(reason):
            return _SamplingRejected("Anthropic rejected the sampling parameters.")
        if error.code == 429 or error.code == 529 or 500 <= error.code <= 599:
            retry_after = parse_retry_after(error.headers.get("Retry-After"))
            return TransientModelError(f"Anthropic returned HTTP {error.code}.", retry_after)
        detail = f": {reason[:200]}" if reason else ""
        return ModelUnavailableError(f"Anthropic returned HTTP {error.code}{detail}.")

    @staticmethod
    def _error_message(error: urllib.error.HTTPError) -> str:
        try:
            message = json.loads(error.read()).get("error", {}).get("message", "")
        except (ValueError, TypeError, AttributeError):
            return ""
        return message if isinstance(message, str) else ""

    @staticmethod
    def _is_context_limit(message: str) -> bool:
        normalized = message.lower()
        return "context" in normalized or "prompt is too long" in normalized

    def _content(self, body: bytes) -> str:
        if not body:
            raise TransientModelError("Anthropic returned an empty reply.")
        try:
            blocks = json.loads(body)["content"]
            text = "".join(block["text"] for block in blocks if block.get("type") == "text")
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise ModelUnavailableError("Anthropic returned an unreadable reply.") from error
        if not text.strip():
            raise TransientModelError("Anthropic returned an empty reply.")
        return text
