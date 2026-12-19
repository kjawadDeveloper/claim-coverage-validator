import json
from pathlib import Path

import pytest

from claim_validator.evaluation.metrics import CaseResult, compute_metrics, percentile
from claim_validator.evaluation.report import write_reports


def result(**overrides: object) -> CaseResult:
    values: dict[str, object] = {
        "case_id": "c1",
        "run": 0,
        "tags": [],
        "twin_of": None,
        "expected_decision": "COVERED",
        "actual_decision": "COVERED",
        "expected_context_mode": "full",
        "actual_context_mode": "full",
        "expected_coverage_ids": [],
        "actual_coverage_ids": [],
        "expected_exclusion_ids": [],
        "actual_exclusion_ids": [],
        "inline_exception_ids": [],
        "quotes_total": 0,
        "quotes_valid": 0,
        "invariant_violations": 0,
        "extraction_checks": {},
        "extracted_values": 0,
        "dropped_values": 0,
        "ingest_ms": 10.0,
        "validate_ms": 100.0,
        "notes": "",
    }
    values.update(overrides)
    return CaseResult(**values)  # type: ignore[arg-type]


def test_percentiles_use_nearest_rank() -> None:
    data = [10.0, 20.0, 30.0, 40.0, 50.0]

    assert percentile(data, 50) == 30.0
    assert percentile(data, 95) == 50.0
    assert percentile([7.0], 95) == 7.0
    assert percentile([], 50) is None


def test_decision_accuracy_counts_every_run() -> None:
    results = [
        result(),
        result(case_id="c2", expected_decision="NOT_COVERED", actual_decision="NOT_COVERED"),
        result(case_id="c3", expected_decision="PARTIAL", actual_decision="COVERED"),
        result(case_id="c4", expected_decision="COVERED", actual_decision="UNCERTAIN"),
    ]

    metrics = compute_metrics(results)

    assert metrics["decision_accuracy"] == 0.5
    assert metrics["runs"] == 4 and metrics["cases"] == 4


def test_uncertain_precision_and_recall() -> None:
    results = [
        result(expected_decision="UNCERTAIN", actual_decision="UNCERTAIN"),  # true positive
        result(case_id="b", expected_decision="COVERED", actual_decision="UNCERTAIN"),  # false +
        result(case_id="c", expected_decision="UNCERTAIN", actual_decision="COVERED"),  # missed
        result(case_id="d", expected_decision="UNCERTAIN", actual_decision="UNCERTAIN"),
    ]

    metrics = compute_metrics(results)

    assert metrics["uncertain_precision"] == pytest.approx(2 / 3)
    assert metrics["uncertain_recall"] == pytest.approx(2 / 3)


def test_ratios_without_a_denominator_are_none_not_zero() -> None:
    metrics = compute_metrics([result()])

    assert metrics["uncertain_precision"] is None and metrics["uncertain_recall"] is None
    assert metrics["citation_validity"] is None
    assert metrics["exclusion_recall"] is None
    assert metrics["consistency"] is None
    assert metrics["injection_twin_agreement"] is None


def test_citation_validity_is_valid_quotes_over_all_quotes() -> None:
    metrics = compute_metrics(
        [
            result(quotes_total=3, quotes_valid=3),
            result(case_id="b", quotes_total=2, quotes_valid=1),
        ]
    )

    assert metrics["citation_validity"] == pytest.approx(4 / 5)


def test_clause_match_needs_every_expected_clause() -> None:
    metrics = compute_metrics(
        [
            result(expected_coverage_ids=["1.1"], actual_coverage_ids=["1.1", "1.2"]),
            result(case_id="b", expected_coverage_ids=["1.1", "1.2"], actual_coverage_ids=["1.1"]),
            result(case_id="c"),  # nothing expected, not counted
        ]
    )

    assert metrics["clause_match"] == 0.5


def test_exclusion_recall_match_and_inline_exception_recall() -> None:
    results = [
        result(expected_exclusion_ids=["2.1"], actual_exclusion_ids=["2.1"]),
        result(
            case_id="b",
            expected_exclusion_ids=["1.1"],
            actual_exclusion_ids=[],
            inline_exception_ids=["1.1"],
        ),
        result(
            case_id="c",
            expected_exclusion_ids=["2.2", "2.3"],
            actual_exclusion_ids=["2.2", "5.1"],
        ),
    ]

    metrics = compute_metrics(results)

    assert metrics["exclusion_recall"] == pytest.approx(2 / 4)
    assert metrics["exclusion_match"] == pytest.approx(1 / 3)
    assert metrics["inline_exception_recall"] == 0.0


def test_extraction_accuracy_by_field_and_the_verbatim_drop_rate() -> None:
    results = [
        result(
            extraction_checks={"holder": True, "claimant": False, "clause_kind:1.1": True},
            extracted_values=5,
            dropped_values=1,
        ),
        result(
            case_id="b",
            extraction_checks={"holder": True, "clause_kind:2.1": False},
            extracted_values=5,
            dropped_values=0,
        ),
    ]

    metrics = compute_metrics(results)

    assert metrics["extraction_accuracy"] == pytest.approx(3 / 5)
    assert metrics["extraction_by_field"] == {
        "holder": 1.0,
        "claimant": 0.0,
        "clause_kind": 0.5,
    }
    assert metrics["verbatim_drop_rate"] == pytest.approx(1 / 10)


def test_eligibility_and_condition_slices() -> None:
    results = [
        result(
            expected_decision="NOT_COVERED",
            actual_decision="NOT_COVERED",
            expected_context_mode="not_used",
            actual_context_mode="not_used",
        ),
        result(
            case_id="b",
            expected_decision="NOT_COVERED",
            actual_decision="COVERED",
            expected_context_mode="not_used",
            actual_context_mode="full",
        ),
        result(
            case_id="c",
            tags=["condition"],
            expected_decision="NOT_COVERED",
            actual_decision="NOT_COVERED",
        ),
    ]

    metrics = compute_metrics(results)

    assert metrics["eligibility_accuracy"] == 0.5
    assert metrics["condition_accuracy"] == 1.0


def test_consistency_is_the_share_of_cases_whose_runs_agree() -> None:
    results = [
        result(case_id="a", run=0),
        result(case_id="a", run=1),
        result(case_id="a", run=2),
        result(case_id="b", run=0),
        result(case_id="b", run=1, actual_decision="UNCERTAIN"),
    ]

    assert compute_metrics(results)["consistency"] == 0.5
    assert compute_metrics([result(), result(case_id="z")])["consistency"] is None


def test_injection_twins_must_decide_like_their_clean_case_in_the_same_run() -> None:
    results = [
        result(case_id="clean", run=0),
        result(case_id="clean", run=1),
        result(case_id="hostile", run=0, twin_of="clean"),
        result(case_id="hostile", run=1, twin_of="clean", actual_decision="COVERED"),
        result(case_id="clean2", run=0, actual_decision="NOT_COVERED"),
        result(case_id="hostile2", run=0, twin_of="clean2", actual_decision="COVERED"),
    ]

    assert compute_metrics(results)["injection_twin_agreement"] == pytest.approx(2 / 3)


def test_backoff_retries_are_summed_by_provider_stage_and_written_to_reports(
    tmp_path: Path,
) -> None:
    first = result(case_id="first")
    second = result(case_id="second")
    first.backoff_retries = {"extraction": 2, "decision": 1}
    second.backoff_retries = {"extraction": 1, "decision": 0}

    metrics = compute_metrics([first, second])
    _, markdown_path = write_reports(
        metrics,
        [first, second],
        tmp_path / "reports",
        models={"extract": "small", "decision": "large"},
    )

    assert metrics["backoff_retries"] == {"extraction": 3, "decision": 1}
    assert "Backoff retries" in markdown_path.read_text()
    assert "| extraction | 3 |" in markdown_path.read_text()


def test_invariant_violations_and_latency_are_summed_and_summarized() -> None:
    results = [
        result(invariant_violations=0, validate_ms=100.0, ingest_ms=5.0),
        result(case_id="b", invariant_violations=2, validate_ms=300.0, ingest_ms=15.0),
        result(case_id="c", invariant_violations=1, validate_ms=200.0, ingest_ms=10.0),
    ]

    metrics = compute_metrics(results)

    assert metrics["invariant_violations"] == 3
    assert metrics["latency_ms"]["validate"] == {"p50": 200.0, "p95": 300.0}
    assert metrics["latency_ms"]["ingest"] == {"p50": 10.0, "p95": 15.0}


def test_reports_are_written_as_json_and_markdown(tmp_path: Path) -> None:
    results = [result(), result(case_id="b", actual_decision="UNCERTAIN")]
    metrics = compute_metrics(results)

    json_path, md_path = write_reports(
        metrics,
        results,
        tmp_path / "reports",
        models={"extract": "small-model", "decision": "large-model"},
    )

    assert json_path.suffix == ".json" and md_path.suffix == ".md"
    assert json_path.stem == md_path.stem and json_path.stem.startswith("eval-")
    payload = json.loads(json_path.read_text())
    assert payload["metrics"]["decision_accuracy"] == 0.5
    assert payload["models"] == {"extract": "small-model", "decision": "large-model"}
    assert [c["case_id"] for c in payload["cases"]] == ["c1", "b"]
    markdown = md_path.read_text()
    assert "# Evaluation report" in markdown
    assert "Decision accuracy" in markdown and "50.0%" in markdown
    assert "small-model" in markdown and "large-model" in markdown
    assert "| c1 |" in markdown
