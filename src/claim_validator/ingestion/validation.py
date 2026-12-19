import unicodedata
from decimal import Decimal, InvalidOperation

MAX_SUBMITTED_AMOUNT = Decimal(1_000_000_000)
_ALLOWED_CONTROLS = frozenset("\t\n\r")
_BIDI_OVERRIDES = frozenset(chr(code) for code in (*range(0x202A, 0x202F), *range(0x2066, 0x206A)))


class InputError(Exception):
    """The submission is structurally invalid; nothing is stored."""


def validate_text(text: str, *, max_chars: int, label: str) -> str:
    """Structure checks only. The text is returned exactly as received, never rewritten."""
    if not text.strip():
        raise InputError(f"The {label} text is empty.")
    if len(text) > max_chars:
        raise InputError(f"The {label} text is longer than {max_chars} characters.")
    _reject_hidden_characters(text, label)
    return text


def validate_filename(filename: str | None) -> str | None:
    if filename is not None:
        _reject_hidden_characters(filename, "file name", allowed=frozenset())
    return filename


def _reject_hidden_characters(
    text: str, label: str, allowed: frozenset[str] = _ALLOWED_CONTROLS
) -> None:
    for char in text:
        if char in _BIDI_OVERRIDES:
            raise InputError(f"The {label} contains a bidirectional override character.")
        if unicodedata.category(char) == "Cc" and char not in allowed:
            raise InputError(f"The {label} contains a control character (U+{ord(char):04X}).")


def parse_submitted_amount(raw: object) -> Decimal | None:
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, str | int | float):
        raise InputError("claimed_amount must be a number or a decimal string.")
    try:
        amount = Decimal(str(raw).strip())
    except InvalidOperation as error:
        raise InputError("claimed_amount is not a valid number.") from error
    exponent = amount.as_tuple().exponent
    if not amount.is_finite() or (isinstance(exponent, int) and exponent < -2):
        raise InputError("claimed_amount must have at most 2 decimal places.")
    if amount <= 0 or amount > MAX_SUBMITTED_AMOUNT:
        raise InputError("claimed_amount must be greater than 0 and at most 1000000000.")
    return amount
