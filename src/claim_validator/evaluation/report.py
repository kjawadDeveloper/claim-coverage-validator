import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from claim_validator.evaluation.metrics import CaseResult

_LABELS = [
    ("decision_accuracy", "Decision accuracy"),
    ("uncertain_precision", "UNCERTAIN precision"),
    ("uncertain_recall", "UNCERTAIN recall"),
    ("citation_validity", "Citation validity"),
    ("clause_match", "Clause match"),
    ("exclusion_recall", "Exclusion recall"),
    ("exclusion_match", "Exclusion match"),
    ("inline_exception_recall", "Inline-exception recall"),
    ("extraction_accuracy", "Extraction accuracy"),
    ("verbatim_drop_rate", "Verbatim-drop rate"),
    ("eligibility_accuracy", "Eligibility accuracy"),
    ("condition_accuracy", "Condition accuracy"),
    ("consistency", "Run-to-run consistency"),
    ("injection_twin_agreement", "Injection-twin agreement"),
]


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _ms(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0f} ms"


def _markdown(metrics: dict[str, Any], results: list[CaseResult], models: dict[str, str]) -> str:
    lines = [
        "# Evaluation report",
        "",
        f"- Extraction model: `{models.get('extract', '?')}`",
        f"- Decision model: `{models.get('decision', '?')}`",
        f"- Cases: {metrics['cases']}, runs: {metrics['runs']}",
        "",
        "## Metrics",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        *(f"| {label} | {_pct(metrics[key])} |" for key, label in _LABELS),
        f"| Invariant violations | {metrics['invariant_violations']} |",
        "",
        "## Extraction accuracy by field",
        "",
        *(f"- {name}: {_pct(value)}" for name, value in metrics["extraction_by_field"].items()),
        "",
        "## Latency",
        "",
        "| Stage | p50 | p95 |",
        "|-------|-----|-----|",
        *(
            f"| {stage} | {_ms(values['p50'])} | {_ms(values['p95'])} |"
            for stage, values in metrics["latency_ms"].items()
        ),
        "",
        "## Backoff retries",
        "",
        "| Stage | Retries |",
        "|-------|---------|",
        *(f"| {stage} | {count} |" for stage, count in metrics["backoff_retries"].items()),
        "",
        "## Cases",
        "",
        "| Case | Run | Expected | Actual | Context | Ingest ms | Validate ms |",
        "|------|-----|----------|--------|---------|-----------|-------------|",
        *(
            f"| {r.case_id} | {r.run} | {r.expected_decision} | {r.actual_decision} | "
            f"{r.actual_context_mode} | {r.ingest_ms:.0f} | {r.validate_ms:.0f} |"
            for r in results
        ),
        "",
    ]
    return "\n".join(lines)


def write_reports(
    metrics: dict[str, Any],
    results: list[CaseResult],
    out_dir: Path,
    models: dict[str, str],
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    json_path = out_dir / f"eval-{stamp}.json"
    md_path = out_dir / f"eval-{stamp}.md"
    payload = {"models": models, "metrics": metrics, "cases": [asdict(r) for r in results]}
    json_path.write_text(json.dumps(payload, indent=2))
    md_path.write_text(_markdown(metrics, results, models))
    return json_path, md_path
