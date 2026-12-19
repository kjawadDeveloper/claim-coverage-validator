from claim_validator.verification.quotes import locate_verbatim

TEXT = "We cover fire,\n  lightning   and windstorm.\tWe do not cover flood."


def test_exact_text_is_found_and_returned_unchanged() -> None:
    assert locate_verbatim(TEXT, "We do not cover flood.") == "We do not cover flood."


def test_whitespace_only_differences_are_accepted_and_the_original_is_returned() -> None:
    found = locate_verbatim(TEXT, "We cover fire, lightning and windstorm.")

    assert found == "We cover fire,\n  lightning   and windstorm."


def test_a_changed_word_is_rejected() -> None:
    assert locate_verbatim(TEXT, "We cover fire, lightning and hail.") is None


def test_case_and_punctuation_must_match() -> None:
    assert locate_verbatim(TEXT, "we cover fire") is None
    assert locate_verbatim(TEXT, "We cover fire;") is None


def test_empty_or_blank_quotes_are_rejected() -> None:
    assert locate_verbatim(TEXT, "") is None
    assert locate_verbatim(TEXT, "  \n ") is None
