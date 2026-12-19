import pytest

from claim_validator.ingestion.validation import InputError, validate_filename, validate_text


@pytest.mark.parametrize("char", ["\x00", "\x07", "\x1b", "\x7f", "\x85"])
def test_control_characters_are_rejected(char: str) -> None:
    with pytest.raises(InputError, match="control character"):
        validate_text(f"Policy text{char}more", max_chars=100, label="policy")


@pytest.mark.parametrize("char", ["\u202a", "\u202e", "\u2066", "\u2069"])
def test_bidirectional_override_characters_are_rejected(char: str) -> None:
    with pytest.raises(InputError, match="bidirectional"):
        validate_text(f"Policy{char}text", max_chars=100, label="policy")


def test_tabs_newlines_and_international_text_are_fine_and_never_rewritten() -> None:
    text = "Price:\t€100\r\nLine two — naïve café 保险\n"

    assert validate_text(text, max_chars=1000, label="claim") == text


def test_filenames_may_not_hide_control_characters() -> None:
    assert validate_filename("policy 2026.pdf") == "policy 2026.pdf"
    assert validate_filename(None) is None
    with pytest.raises(InputError):
        validate_filename("evil\x00.pdf")
    with pytest.raises(InputError):
        validate_filename("a\nb.pdf")
