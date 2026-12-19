import io
import json
from pathlib import Path

import pytest

import claim_validator.cli.evaluate as evaluate_module
from claim_validator.cli.evaluate import main
from claim_validator.evaluation.cases import EvalCase, ExpectedExtraction, ExpectedOutcome
from claim_validator.evaluation.runner import run_all, run_case
from claim_validator.reasoning.base import ModelUnavailableError
from claim_validator.schemas import (
    ClaimExtraction,
    ClaimIdentification,
    Decision,
    IncidentOverview,
    PolicyholderDetails,
    PolicyIdentification,
)
from tests.conftest import fixture_text
from tests.factories import covered_output
from tests.fakes import FakeReasoner
from tests.scripted_policy import scripted_extraction

POLICY = fixture_text("policy_homeowner.md")
CLAIM = fixture_text("claim_covered.txt")


NEW_IDS: dict[str, object] = {
    "coverage_clause_ids": ["coverage"],
    "deductible_clause_id": "deductible",
    "restriction_verdicts": [
        {"clause_id": clause_id, "verdict": "does_not_apply"}
        for clause_id in ("coverage", "2.1", "2.2", "2.3")
    ],
    "evidence": [
        {
            "clause_id": "coverage",
            "quote": "sudden and accidental discharge of water from a plumbing system",
        }
    ],
}


def covered_case(**overrides: object) -> EvalCase:
    values: dict[str, object] = {
        "id": "covered",
        "tags": ["core"],
        "policy_text": POLICY,
        "claim": CLAIM,
        "expected": ExpectedOutcome(
            decision=Decision.COVERED, coverage_clause_ids=["coverage"], exclusion_ids=[]
        ),
        "expected_extraction": ExpectedExtraction(
            holder_text="Maria Alvarez",
            claimant_text="Maria Alvarez",
            period_start="2026-01-01",
            period_end="2026-12-31",
            incident_date="2026-03-10",
            claimed_amount="4200.00",
            clause_kinds={"2.1": "exclusion", "coverage": "coverage"},
        ),
    }
    values.update(overrides)
    return EvalCase(**values)  # type: ignore[arg-type]


def working_reasoner(**changes: object) -> FakeReasoner:
    return FakeReasoner(
        policy=scripted_extraction(POLICY).model_copy(
            update={
                "policyholder": PolicyholderDetails(name="Maria Alvarez"),
                "identification": PolicyIdentification(period="1 January 2026 to 31 December 2026"),
            }
        ),
        claim=ClaimExtraction(
            identification=ClaimIdentification(policy_holder="Maria Alvarez"),
            incident=IncidentOverview(incident_date="10 March 2026", reported_date="12 March 2026"),
        ),
        decision=covered_output(**{**NEW_IDS, **changes}),
    )


def test_a_run_records_backoff_retries_for_ingestion_validation_and_decision() -> None:
    reasoner = working_reasoner()
    snapshots = iter(
        [
            {"extract": 0, "decision": 0},
            {"extract": 3, "decision": 1},
        ]
    )
    reasoner.backoff_retry_counts = lambda: next(snapshots)

    outcome = run_case(covered_case(), 0, reasoner)

    assert getattr(outcome, "backoff_retries", None) == {"extraction": 3, "decision": 1}


def test_a_run_reports_decision_citations_extraction_and_timings() -> None:
    outcome = run_case(covered_case(), 0, working_reasoner())

    assert (outcome.case_id, outcome.run) == ("covered", 0)
    assert outcome.expected_decision == outcome.actual_decision == "COVERED"
    assert outcome.actual_context_mode == "full"
    assert outcome.actual_coverage_ids == ["coverage"]
    assert (outcome.quotes_total, outcome.quotes_valid) == (1, 1)
    assert outcome.invariant_violations == 0
    assert all(outcome.extraction_checks.values())
    assert {
        "holder",
        "claimant",
        "period_start",
        "period_end",
        "incident_date",
        "claimed_amount",
        "clause_kind:coverage",
        "clause_kind:2.1",
    } <= set(outcome.extraction_checks)
    assert outcome.ingest_ms >= 0 and outcome.validate_ms >= 0
    assert outcome.dropped_values == 0 and outcome.extracted_values >= 4


def test_wrong_extractions_are_recorded_as_failed_checks() -> None:
    reasoner = working_reasoner()
    scripted = scripted_extraction(POLICY)
    reasoner.policy = scripted.model_copy(
        update={
            "policyholder": PolicyholderDetails(name="Maria Alvarez"),
            "coverage": scripted.coverage + "\n\n" + scripted.exclusions[0].text,
            "exclusions": scripted.exclusions[1:],
        }
    )

    outcome = run_case(covered_case(), 0, reasoner)

    assert outcome.extraction_checks["clause_kind:2.1"] is False
    assert outcome.extraction_checks["period_start"] is False


def test_invented_values_count_as_dropped() -> None:
    reasoner = working_reasoner()
    reasoner.claim = ClaimExtraction(
        identification=ClaimIdentification(policy_holder="Nobody"),
        incident=IncidentOverview(incident_date="10 March 2026"),
    )

    outcome = run_case(covered_case(), 0, reasoner)

    assert outcome.dropped_values == 1
    assert outcome.extraction_checks["claimant"] is False


def test_unverifiable_quotes_show_up_in_the_citation_counts() -> None:
    reasoner = working_reasoner(
        evidence=[{"clause_id": "coverage", "quote": "We pay for everything."}]
    )

    outcome = run_case(covered_case(), 0, reasoner)

    assert outcome.actual_decision == "UNCERTAIN"  # downgraded, so no unverified quote is returned
    assert (outcome.quotes_total, outcome.quotes_valid) == (0, 0)


def test_every_case_is_run_the_requested_number_of_times() -> None:
    results = run_all([covered_case(), covered_case(id="again")], working_reasoner(), 3)

    assert [(r.case_id, r.run) for r in results] == [
        ("covered", 0),
        ("covered", 1),
        ("covered", 2),
        ("again", 0),
        ("again", 1),
        ("again", 2),
    ]


def test_an_unreachable_model_stops_the_run() -> None:
    reasoner = working_reasoner()
    reasoner.policy = ModelUnavailableError("down")  # type: ignore[assignment]
    reasoner.claim = ModelUnavailableError("down")  # type: ignore[assignment]

    with pytest.raises(ModelUnavailableError):
        run_all([covered_case()], reasoner, 1)


def write_case_files(root: Path) -> None:
    (root / "policies").mkdir(parents=True)
    (root / "policies" / "home.md").write_text(POLICY)
    (root / "cases" / "core").mkdir(parents=True)
    (root / "cases" / "core" / "covered.json").write_text(
        json.dumps(
            {
                "id": "covered",
                "policy_file": "home.md",
                "claim": CLAIM,
                "expected": {"decision": "COVERED", "coverage_clause_ids": ["coverage"]},
            }
        )
    )


def test_the_command_writes_json_and_markdown_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin", _InputStream("yes\n", is_tty=True))
    write_case_files(tmp_path)
    lines: list[str] = []

    code = main(
        [
            "--cases",
            str(tmp_path / "cases"),
            "--policies",
            str(tmp_path / "policies"),
            "--runs",
            "2",
            "--out",
            str(tmp_path / "reports"),
        ],
        env={"ANTHROPIC_EXTRACT_MODEL": "tiny", "ANTHROPIC_DECISION_MODEL": "big"},
        reasoner=working_reasoner(),
        out=lines.append,
    )

    assert code == 0
    reports = sorted((tmp_path / "reports").iterdir())
    assert [p.suffix for p in reports] == [".json", ".md"]
    payload = json.loads(reports[0].read_text())
    assert payload["models"] == {"extract": "tiny", "decision": "big"}
    assert payload["metrics"]["runs"] == 2 and payload["metrics"]["decision_accuracy"] == 1.0
    assert payload["metrics"]["consistency"] == 1.0
    assert any("Decision accuracy" in line for line in lines)


def test_only_runs_the_named_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", _InputStream("yes\n", is_tty=True))
    write_case_files(tmp_path)
    other = json.loads((tmp_path / "cases" / "core" / "covered.json").read_text())
    other["id"] = "other"
    (tmp_path / "cases" / "core" / "other.json").write_text(json.dumps(other))

    code = main(
        [*_paths(tmp_path), "--only", "other"],
        env={},
        reasoner=working_reasoner(),
        out=[].append,
    )

    assert code == 0
    report = next((tmp_path / "reports").glob("*.json"))
    assert {c["case_id"] for c in json.loads(report.read_text())["cases"]} == {"other"}


def test_only_with_an_unknown_id_runs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin", _InputStream("yes\n", is_tty=True))
    write_case_files(tmp_path)
    lines: list[str] = []

    code = main(
        [*_paths(tmp_path), "--only", "nope"],
        env={},
        reasoner=working_reasoner(),
        out=lines.append,
    )

    assert code == 2
    assert not (tmp_path / "reports").exists()
    assert any("No case with id: nope" in line for line in lines)


def _paths(root: Path) -> list[str]:
    return [
        "--cases",
        str(root / "cases"),
        "--policies",
        str(root / "policies"),
        "--out",
        str(root / "reports"),
    ]


class _InputStream(io.StringIO):
    def __init__(self, value: str, *, is_tty: bool) -> None:
        super().__init__(value)
        self._is_tty = is_tty

    def isatty(self) -> bool:
        return self._is_tty


@pytest.mark.parametrize(
    ("answer", "is_tty"),
    [("no\n", True), ("\n", True), ("", True), ("yes\n", False)],
)
def test_hosted_evaluation_never_constructs_model_without_interactive_yes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: str, is_tty: bool
) -> None:

    write_case_files(tmp_path)
    created: list[str] = []
    monkeypatch.setattr("sys.stdin", _InputStream(answer, is_tty=is_tty))

    def fake_factory(_settings: object) -> FakeReasoner:
        created.append("constructed")
        return working_reasoner()

    monkeypatch.setattr(evaluate_module, "build_reasoner", fake_factory)
    lines: list[str] = []
    code = main(
        [
            "--cases",
            str(tmp_path / "cases"),
            "--policies",
            str(tmp_path / "policies"),
            "--runs",
            "1",
            "--out",
            str(tmp_path / "reports"),
        ],
        env={
            "ANTHROPIC_API_KEY": "sk-test-not-real",
            "CLAIM_EVAL_CONFIRM": "yes",
        },
        out=lines.append,
    )

    assert code != 0
    assert created == []
    assert not (tmp_path / "reports").exists()
    assert any("charg" in line.lower() or "cost" in line.lower() for line in lines)


def test_hosted_evaluation_proceeds_after_interactive_yes_without_real_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    write_case_files(tmp_path)
    created: list[str] = []
    monkeypatch.setattr("sys.stdin", _InputStream("yes\n", is_tty=True))

    def fake_factory(_settings: object) -> FakeReasoner:
        created.append("constructed")
        return working_reasoner()

    monkeypatch.setattr(evaluate_module, "build_reasoner", fake_factory)
    lines: list[str] = []
    code = main(
        [
            "--cases",
            str(tmp_path / "cases"),
            "--policies",
            str(tmp_path / "policies"),
            "--runs",
            "1",
            "--out",
            str(tmp_path / "reports"),
        ],
        env={"ANTHROPIC_API_KEY": "sk-test-not-real"},
        out=lines.append,
    )

    assert code == 0
    assert created == ["constructed"]
    assert any("charg" in line.lower() or "cost" in line.lower() for line in lines)
    assert len(list((tmp_path / "reports").glob("*.json"))) == 1


def test_evaluation_has_no_auto_confirmation_flag(monkeypatch: pytest.MonkeyPatch) -> None:

    created: list[str] = []
    monkeypatch.setattr(
        evaluate_module, "build_reasoner", lambda _settings: created.append("called")
    )

    with pytest.raises(SystemExit) as error:
        main(["--yes"], env={})

    assert error.value.code == 2
    assert created == []


def test_the_command_exits_3_when_the_model_is_unreachable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin", _InputStream("yes\n", is_tty=True))
    write_case_files(tmp_path)
    reasoner = working_reasoner()
    reasoner.policy = ModelUnavailableError("down")  # type: ignore[assignment]
    reasoner.claim = ModelUnavailableError("down")  # type: ignore[assignment]
    lines: list[str] = []

    code = main(
        [
            "--cases",
            str(tmp_path / "cases"),
            "--policies",
            str(tmp_path / "policies"),
            "--runs",
            "1",
            "--out",
            str(tmp_path / "reports"),
        ],
        env={},
        reasoner=reasoner,
        out=lines.append,
    )

    assert code == 3
    assert any("provider unavailable" in line.lower() for line in lines)
    assert not (tmp_path / "reports").exists()
