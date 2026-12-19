"""Retry extraction for documents left pending (model was down) or failed. Local only."""

import argparse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from claim_validator.config import Settings
from claim_validator.ingestion.service import IngestionService
from claim_validator.logging_setup import configure_logging
from claim_validator.models import ExtractionStatus
from claim_validator.reasoning.base import CoverageReasoner, ModelUnavailableError
from claim_validator.reasoning.factory import build_reasoner
from claim_validator.storage import SqliteRepository

_RETRYABLE = (ExtractionStatus.PENDING, ExtractionStatus.FAILED)


@dataclass
class _Tally:
    ready: int = 0
    failed: int = 0
    pending: int = 0

    def add(self, status: ExtractionStatus) -> None:
        if status is ExtractionStatus.READY:
            self.ready += 1
        elif status is ExtractionStatus.FAILED:
            self.failed += 1
        else:
            self.pending += 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claim-extract", description="Retry extraction for pending or failed documents."
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--policies", action="store_true")
    scope.add_argument("--claims", action="store_true")
    scope.add_argument("--all", action="store_true", help="policies and claims (the default)")
    parser.add_argument("--id", dest="document_id", help="retry only this document")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    reasoner: CoverageReasoner | None = None,
    out: Callable[[str], None] = print,
) -> int:
    args = _parser().parse_args(argv)
    settings = Settings.from_env(env)
    if settings.debug_documents:
        configure_logging()
    repository = SqliteRepository(settings.db_path)
    service = IngestionService(
        repository, reasoner or build_reasoner(settings), debug_documents=settings.debug_documents
    )
    policies = [] if args.claims else [p for s in _RETRYABLE for p in repository.list_policies(s)]
    claims = [] if args.policies else [c for s in _RETRYABLE for c in repository.list_claims(s)]
    if args.document_id:
        policies = [p for p in policies if p.policy_id == args.document_id]
        claims = [c for c in claims if c.claim_id == args.document_id]
        if not policies and not claims:
            out(f"No document with id {args.document_id} needs extraction.")
            return 2
    tally = _Tally()
    try:
        for policy in policies:
            result = service.ensure_policy_extracted(policy)
            tally.add(result.extraction_status)
            out(
                _line(
                    "policy",
                    result.policy_id,
                    result.extraction_status,
                    result.dropped_fields,
                    result.extraction_error,
                )
            )
        for claim in claims:
            result_claim = service.ensure_claim_extracted(claim)
            tally.add(result_claim.extraction_status)
            out(
                _line(
                    "claim",
                    result_claim.claim_id,
                    result_claim.extraction_status,
                    result_claim.dropped_fields,
                    result_claim.extraction_error,
                )
            )
    except ModelUnavailableError as error:
        out(f"The model provider is unreachable ({error}); the remaining documents stay pending.")
        return 3
    out(f"Done: {tally.ready} ready, {tally.failed} failed, {tally.pending} pending.")
    return 0


def _line(
    kind: str,
    doc_id: str,
    status: ExtractionStatus,
    dropped: list[str],
    error: str | None,
) -> str:
    extra = f" (dropped: {', '.join(dropped)})" if dropped else ""
    extra += f" - {error}" if error else ""
    return f"{kind} {doc_id}: {status.value}{extra}"


if __name__ == "__main__":
    raise SystemExit(main())
