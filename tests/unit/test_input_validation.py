from decimal import Decimal

import pytest

from claim_validator.ingestion.validation import InputError, parse_submitted_amount, validate_text


def test_blank_text_is_rejected() -> None:
    with pytest.raises(InputError, match="empty"):
        validate_text("  \n ", max_chars=100, label="policy")


def test_text_over_the_limit_is_rejected_and_at_the_limit_is_kept() -> None:
    assert validate_text("x" * 100, max_chars=100, label="policy") == "x" * 100
    with pytest.raises(InputError, match="100"):
        validate_text("x" * 101, max_chars=100, label="policy")


def test_valid_text_is_returned_unchanged() -> None:
    text = "  keeps\tits   spacing\n"

    assert validate_text(text, max_chars=100, label="claim") == text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(None, None), ("1250.50", Decimal("1250.50")), (300, Decimal("300")), ("10", Decimal("10"))],
)
def test_submitted_amounts_are_normalized(raw: object, expected: Decimal | None) -> None:
    assert parse_submitted_amount(raw) == expected


@pytest.mark.parametrize("raw", ["0", "-5", "abc", "1.234", "1000000001", True, [1]])
def test_bad_submitted_amounts_are_rejected(raw: object) -> None:
    with pytest.raises(InputError):
        parse_submitted_amount(raw)
