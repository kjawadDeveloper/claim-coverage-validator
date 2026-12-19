import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from typing import Any

_DOCUMENT_CONTEXT: ContextVar[tuple[str, str] | None] = ContextVar("document_debug", default=None)
_DOCUMENT_LOGGER = logging.getLogger("claim_validator.document_debug")


class JsonFormatter(logging.Formatter):
    """One JSON object per record; sensitive document events require explicit opt-in."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "event": record.getMessage(),
            "level": record.levelname,
            "logger": record.name,
        }
        payload.update(getattr(record, "fields", {}))
        return json.dumps(payload, default=str)


def log_event(logger: logging.Logger, event: str, **fields: object) -> None:
    logger.info(event, extra={"fields": fields})


@contextmanager
def document_debug_context(enabled: bool, entity: str, document_id: str) -> Iterator[None]:
    token = _DOCUMENT_CONTEXT.set((entity, document_id) if enabled else None)
    try:
        yield
    finally:
        _DOCUMENT_CONTEXT.reset(token)


def document_debug_enabled() -> bool:
    return _DOCUMENT_CONTEXT.get() is not None


def document_debug_event(event: str, **fields: object) -> None:
    context = _DOCUMENT_CONTEXT.get()
    if context is None:
        return
    # Diagnostic output must never change ingestion or extraction behavior.
    with suppress(Exception):
        log_event(_DOCUMENT_LOGGER, event, entity=context[0], document_id=context[1], **fields)


def configure_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger("claim_validator")
    if any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level)
