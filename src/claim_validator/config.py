import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
DEFAULT_MAX_RETRIES = 2
DEFAULT_TRANSIENT_RETRIES = 3
DEFAULT_BACKOFF_BASE_SECONDS = 0.5
DEFAULT_BACKOFF_MAX_SECONDS = 8.0
DEFAULT_TIMEOUT_SECONDS = 300.0
DEFAULT_DB_PATH = "./data/claims.db"


@dataclass(frozen=True)
class Settings:
    extract_model: str
    decision_model: str
    max_retries: int
    db_path: Path
    model_transient_retries: int = DEFAULT_TRANSIENT_RETRIES
    model_backoff_base_seconds: float = DEFAULT_BACKOFF_BASE_SECONDS
    model_backoff_max_seconds: float = DEFAULT_BACKOFF_MAX_SECONDS
    anthropic_api_key: str | None = field(default=None, repr=False)
    anthropic_model: str = DEFAULT_ANTHROPIC_MODEL
    model_timeout: float = DEFAULT_TIMEOUT_SECONDS
    debug_documents: bool = False

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        values = os.environ if env is None else env
        anthropic_api_key = values.get("ANTHROPIC_API_KEY") or None
        anthropic_model = values.get("ANTHROPIC_MODEL") or DEFAULT_ANTHROPIC_MODEL
        return cls(
            extract_model=values.get("ANTHROPIC_EXTRACT_MODEL") or anthropic_model,
            decision_model=values.get("ANTHROPIC_DECISION_MODEL") or anthropic_model,
            max_retries=_read_int(values, "MODEL_MAX_RETRIES", DEFAULT_MAX_RETRIES),
            db_path=Path(values.get("CLAIM_DB_PATH", DEFAULT_DB_PATH)),
            model_transient_retries=_read_nonnegative_int(
                values, "MODEL_TRANSIENT_RETRIES", DEFAULT_TRANSIENT_RETRIES
            ),
            model_backoff_base_seconds=_read_positive_float(
                values, "MODEL_BACKOFF_BASE_SECONDS", DEFAULT_BACKOFF_BASE_SECONDS
            ),
            model_backoff_max_seconds=_read_positive_float(
                values, "MODEL_BACKOFF_MAX_SECONDS", DEFAULT_BACKOFF_MAX_SECONDS
            ),
            anthropic_api_key=anthropic_api_key,
            anthropic_model=anthropic_model,
            model_timeout=_read_timeout(values),
            debug_documents=_read_document_debug(values),
        )


def _read_document_debug(values: Mapping[str, str]) -> bool:
    raw = values.get("CLAIM_DEBUG_DOCUMENTS", "false").strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ValueError("CLAIM_DEBUG_DOCUMENTS must be true or false")


def _read_int(values: Mapping[str, str], name: str, default: int) -> int:
    raw = values.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from error


def _read_nonnegative_int(values: Mapping[str, str], name: str, default: int) -> int:
    value = _read_int(values, name, default)
    if value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _read_positive_float(values: Mapping[str, str], name: str, default: float) -> float:
    raw = values.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be a positive number of seconds") from error
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive finite number of seconds")
    return value


def _read_timeout(values: Mapping[str, str]) -> float:
    raw = values.get("MODEL_TIMEOUT")
    if raw is None:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        return float(raw)
    except ValueError as error:
        raise ValueError(f"MODEL_TIMEOUT must be a number of seconds, got {raw!r}") from error
