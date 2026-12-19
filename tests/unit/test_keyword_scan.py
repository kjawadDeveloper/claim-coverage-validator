import pytest

from claim_validator.selection.keyword_scan import matches_restriction_keywords


@pytest.mark.parametrize(
    "text",
    [
        "Coverage applies except for vacant dwellings.",
        "Damage is excluded when caused by mold.",
        "Flood is not covered.",
        "We pay unless the owner was negligent.",
        "Payment is made provided that notice was given.",
        "This cover is subject to the limit in Section 4.",
        "This clause does not apply to boats.",
        "EXCEPT as stated below.",
    ],
)
def test_restriction_keywords_are_detected(text: str) -> None:
    assert matches_restriction_keywords(text)


@pytest.mark.parametrize(
    "text",
    [
        "We cover fire.",
        "The deductible is $500.",
        "Exceptional care is taken.",
        "A subjective view.",
    ],
)
def test_plain_clauses_and_lookalike_words_are_not_flagged(text: str) -> None:
    assert not matches_restriction_keywords(text)
