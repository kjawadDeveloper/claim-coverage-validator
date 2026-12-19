"""Offline evaluation: labelled invented cases through the real pipeline and models."""

import argparse
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from claim_validator.config import Settings
from claim_validator.evaluation.cases import load_cases
from claim_validator.evaluation.metrics import compute_metrics
from claim_validator.evaluation.report import write_reports
from claim_validator.evaluation.runner import run_all
from claim_validator.reasoning.base import CoverageReasoner, ModelUnavailableError
from claim_validator.reasoning.factory import build_reasoner


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claim-eval", description="Run labelled invented cases and write local reports."
    )
    parser.add_argument("--cases", type=Path, default=Path("evals/cases"))
    parser.add_argument("--policies", type=Path, default=Path("evals/policies"))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", type=Path, default=Path("reports"))
    parser.add_argument(
        "--only",
        action="append",
        metavar="CASE_ID",
        help="Run only the case with this id; repeat the option to run several.",
    )
    return parser


def _confirm_paid_evaluation(out: Callable[[str], None]) -> bool:
    out("Anthropic evaluation may incur charges. Type yes to continue:")
    try:
        confirmed = sys.stdin.isatty() and sys.stdin.readline().strip() == "yes"
    except (EOFError, OSError):
        confirmed = False
    if not confirmed:
        out("Evaluation cancelled; no paid model calls were made.")
    return confirmed


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    reasoner: CoverageReasoner | None = None,
    out: Callable[[str], None] = print,
) -> int:
    args = _parser().parse_args(argv)
    settings = Settings.from_env(env)
    if not _confirm_paid_evaluation(out):
        return 1
    try:
        cases = load_cases(args.cases, args.policies)
    except ValueError as error:
        out(f"Cannot load the evaluation cases: {error}")
        return 2
    if args.only:
        unknown = sorted(set(args.only) - {case.id for case in cases})
        if unknown:
            out(f"No case with id: {', '.join(unknown)}. Nothing was run.")
            return 2
        cases = [case for case in cases if case.id in args.only]
    try:
        results = run_all(cases, reasoner or build_reasoner(settings), max(1, args.runs))
    except ModelUnavailableError as error:
        out(f"Model provider unavailable ({error}). Nothing was written.")
        return 3
    metrics = compute_metrics(results)
    models = {"extract": settings.extract_model, "decision": settings.decision_model}
    json_path, md_path = write_reports(metrics, results, args.out, models)
    accuracy = metrics["decision_accuracy"]
    out(
        f"Decision accuracy: {accuracy:.1%} over {metrics['runs']} runs of {metrics['cases']} cases"
    )
    out(f"Invariant violations: {metrics['invariant_violations']}")
    out(f"Reports: {json_path} and {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
