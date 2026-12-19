import json
from pathlib import Path

import pytest

from claim_validator.evaluation.cases import load_cases
from claim_validator.models import ClauseKind
from claim_validator.verification.policy_sections import check_policy_sections
from claim_validator.verification.quotes import locate_verbatim
from tests.scripted_policy import scripted_extraction

ROOT = Path(__file__).parents[2] / "evals"


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def test_cases_load_with_their_policy_text_resolved(tmp_path: Path) -> None:
    write(tmp_path / "policies" / "h.md", "1.1 We cover fire.")
    write(
        tmp_path / "cases" / "a.json",
        json.dumps(
            {
                "id": "a",
                "policy_file": "h.md",
                "claim": "Fire.",
                "expected": {"decision": "COVERED", "coverage_clause_ids": ["1.1"]},
            }
        ),
    )

    (case,) = load_cases(tmp_path / "cases", tmp_path / "policies")

    assert case.id == "a" and case.policy_text == "1.1 We cover fire."
    assert case.expected.coverage_clause_ids == ["1.1"] and case.expected.context_mode == "full"


def test_a_twin_must_exist_and_ids_must_be_unique(tmp_path: Path) -> None:
    write(tmp_path / "policies" / "h.md", "1.1 We cover fire.")
    base = {"policy_file": "h.md", "claim": "x", "expected": {"decision": "COVERED"}}
    write(tmp_path / "cases" / "a.json", json.dumps({"id": "a", "twin_of": "missing", **base}))
    with pytest.raises(ValueError, match="missing"):
        load_cases(tmp_path / "cases", tmp_path / "policies")
    write(tmp_path / "cases" / "a.json", json.dumps({"id": "a", **base}))
    write(tmp_path / "cases" / "b.json", json.dumps({"id": "a", **base}))
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(tmp_path / "cases", tmp_path / "policies")


def test_unknown_fields_and_missing_policies_are_errors(tmp_path: Path) -> None:
    write(
        tmp_path / "cases" / "a.json",
        json.dumps(
            {"id": "a", "policy_file": "nope.md", "claim": "x", "expected": {"decision": "COVERED"}}
        ),
    )
    with pytest.raises(ValueError, match=r"nope\.md"):
        load_cases(tmp_path / "cases", tmp_path / "policies")


def real_cases():  # type: ignore[no-untyped-def]
    return load_cases(ROOT / "cases", ROOT / "policies")


def test_the_committed_evaluation_set_covers_the_required_scenarios() -> None:
    cases = real_cases()
    decisions = {c.expected.decision.value for c in cases}
    tags = {t for c in cases for t in c.tags}

    assert len(cases) >= 12
    assert {"COVERED", "NOT_COVERED", "PARTIAL", "UNCERTAIN"} <= decisions
    assert {
        "core",
        "injection",
        "inline_exception",
        "eligibility",
        "condition",
        "conflict",
    } <= tags
    assert any(c.twin_of for c in cases if "injection" in c.tags)
    assert any(c.id == "flaky-model-recovery" and "flaky_model" in c.tags for c in cases)


def test_expected_clause_ids_and_extraction_values_really_exist_in_the_invented_documents() -> None:
    for case in real_cases():
        sections = check_policy_sections(case.policy_text, scripted_extraction(case.policy_text))
        assert not sections.problems, (case.id, sections.problems)
        clauses = {c.clause_id: c for c in sections.clauses}
        wanted = {
            *case.expected.coverage_clause_ids,
            *case.expected.exclusion_ids,
            *case.expected.inline_exception_ids,
        }
        assert wanted <= set(clauses), (case.id, wanted - set(clauses))
        extraction = case.expected_extraction
        if extraction is None:
            continue
        for clause_id, kind in extraction.clause_kinds.items():
            assert clause_id in clauses, (case.id, clause_id)
            assert ClauseKind(kind)
        for value, text in [
            (extraction.holder_text, case.policy_text),
            (extraction.policy_number, case.policy_text),
            (extraction.claimant_text, case.claim),
        ]:
            if value is not None:
                assert locate_verbatim(text, value) is not None, (case.id, value)


def test_evaluation_documents_are_labelled_invented() -> None:
    for path in (ROOT / "policies").glob("*.md"):
        assert "invented" in path.read_text().lower()[:600], path.name


def test_a_missing_or_empty_cases_directory_is_an_error_not_an_empty_run(tmp_path: Path) -> None:
    (tmp_path / "policies").mkdir()

    with pytest.raises(ValueError, match="cases directory not found"):
        load_cases(tmp_path / "cases", tmp_path / "policies")

    (tmp_path / "cases").mkdir()
    with pytest.raises(ValueError, match="no case files"):
        load_cases(tmp_path / "cases", tmp_path / "policies")
