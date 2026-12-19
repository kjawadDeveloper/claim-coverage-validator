"""Scripted stand-ins for the model client. Deliberately free of any dspy import."""

from collections import deque
from collections.abc import Sequence

from claim_validator.reasoning.base import ChatMessage, ModelUnavailableError


class ScriptedModelClient:
    """Returns queued responses in order and records every request it receives."""

    def __init__(self, role: str, responses: Sequence[str | Exception] = ()) -> None:
        self.role = role
        self.requests: list[list[ChatMessage]] = []
        self._queue: deque[str | Exception] = deque(responses)

    def push(self, *responses: str | Exception) -> None:
        self._queue.extend(responses)

    def complete(self, messages: Sequence[ChatMessage]) -> str:
        self.requests.append(list(messages))
        if not self._queue:
            raise AssertionError(f"no scripted response left for the {self.role} client")
        item = self._queue.popleft()
        if isinstance(item, Exception):
            raise item
        return item


def unavailable() -> ModelUnavailableError:
    return ModelUnavailableError("scripted: model server is down")
