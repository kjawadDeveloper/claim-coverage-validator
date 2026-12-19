import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from claim_validator.reasoning.base import ModelUnavailableError


class TransientModelError(ModelUnavailableError):
    """A provider failure that is safe to retry."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def retry_call[T](
    operation: Callable[[], T],
    *,
    retries: int,
    base_seconds: float,
    max_seconds: float,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
    on_retry: Callable[[float], None] | None = None,
) -> T:
    """Run an operation, retrying transient failures with bounded exponential jitter."""
    for attempt in range(retries + 1):
        try:
            return operation()
        except TransientModelError as error:
            if attempt == retries:
                raise ModelUnavailableError(str(error)) from error
            ceiling = min(max_seconds, base_seconds * (2**attempt))
            delay = (
                min(max_seconds, max(0.0, error.retry_after))
                if error.retry_after is not None
                else rng(0.0, ceiling)
            )
            if on_retry is not None:
                on_retry(delay)
            sleep(delay)
    raise AssertionError("unreachable")


def parse_retry_after(value: str | None) -> float | None:
    """Parse Retry-After as seconds or an HTTP date; ignore invalid values."""
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())
