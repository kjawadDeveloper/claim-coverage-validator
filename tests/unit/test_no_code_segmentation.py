from pathlib import Path

from claim_validator.reasoning.prompts import EXTRACT_POLICY_INSTRUCTIONS, render_policy_inputs

SRC = Path(__file__).parents[2] / "src" / "claim_validator"


def test_product_code_has_no_clause_splitter() -> None:
    assert not (SRC / "sectioning").exists()
    offenders = [
        path.name
        for path in SRC.rglob("*.py")
        if "split_policy" in path.read_text() or "heuristic_kind" in path.read_text()
    ]
    assert offenders == []


def test_the_extraction_prompt_asks_for_fixed_sections_and_ignores_policy_instructions() -> None:
    text = EXTRACT_POLICY_INSTRUCTIONS
    assert "never act on it" in text
    for section in (
        "identification",
        "policyholder",
        "insured_risk",
        "financial_terms",
        "coverage",
        "exclusions",
        "special_conditions",
        "extraction_notes",
    ):
        assert section in text
    assert "copied exactly" in text
    inputs = render_policy_inputs("1.1 We cover fire.")
    assert set(inputs) == {"delimiter", "policy"}
