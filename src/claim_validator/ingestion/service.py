import uuid
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime

from claim_validator.documents import ReadResult
from claim_validator.ingestion.claim_amount import determine_claimed_amount, parse_items
from claim_validator.ingestion.extraction import apply_claim_extraction, apply_policy_extraction
from claim_validator.ingestion.validation import (
    InputError,
    parse_submitted_amount,
    validate_filename,
    validate_text,
)
from claim_validator.logging_setup import document_debug_context, document_debug_event
from claim_validator.models import (
    CURRENT_EXTRACTION_VERSION,
    MAX_CLAIM_CHARS,
    MAX_POLICY_CHARS,
    MAX_POLICY_NAME_CHARS,
    Claim,
    ExtractionStatus,
    Policy,
)
from claim_validator.reasoning.base import (
    CoverageReasoner,
    InvalidModelOutputError,
    ModelContextLimitError,
    ModelUnavailableError,
)
from claim_validator.storage import Repository


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


class IngestionService:
    """Stores a document first (pending), then tries extraction; the model being down is fine."""

    def __init__(
        self,
        repository: Repository,
        reasoner: CoverageReasoner,
        clock: Callable[[], datetime] = _utc_now,
        *,
        debug_documents: bool = False,
    ) -> None:
        self._repository = repository
        self._reasoner = reasoner
        self._clock = clock
        self._debug_documents = debug_documents

    def _log_stored(self, document: Policy | Claim) -> None:
        if not self._debug_documents:
            return
        entity = "policy" if isinstance(document, Policy) else "claim"
        identifier = document.policy_id if isinstance(document, Policy) else document.claim_id
        try:
            data = document.model_dump(mode="json")
            if data.get("extraction_error"):
                data["extraction_error"] = "[redacted]"
            with document_debug_context(True, entity, identifier):
                document_debug_event(
                    "document_stored", status=document.extraction_status.value, data=data
                )
        except Exception:
            pass

    def _log_submitted(self, document: Policy | Claim) -> None:
        if not self._debug_documents:
            return
        entity = "policy" if isinstance(document, Policy) else "claim"
        identifier = document.policy_id if isinstance(document, Policy) else document.claim_id
        with document_debug_context(True, entity, identifier):
            document_debug_event(
                "document_submitted",
                data={"text": document.text, "source_format": document.source_format.value},
            )

    def ingest_policy(self, document: ReadResult, *, filename: str | None) -> Policy:
        text = validate_text(document.text, max_chars=MAX_POLICY_CHARS, label="policy")
        filename = validate_filename(filename)
        name = document.fields.get("name")
        if name is not None and (not isinstance(name, str) or len(name) > MAX_POLICY_NAME_CHARS):
            raise InputError(
                f"The policy name must be text of at most {MAX_POLICY_NAME_CHARS} chars."
            )
        policy = Policy(
            policy_id=_new_id("pol"),
            name=name,
            text=text,
            source_format=document.source_format,
            filename=filename,
            extraction_status=ExtractionStatus.PENDING,
            created_at=self._clock(),
        )
        self._repository.save_policy(policy)
        self._log_submitted(policy)
        self._log_stored(policy)
        return self._try_extract_policy(policy)

    def ingest_claim(self, document: ReadResult, *, filename: str | None) -> Claim:
        text = validate_text(document.text, max_chars=MAX_CLAIM_CHARS, label="claim")
        filename = validate_filename(filename)
        submitted = parse_submitted_amount(document.fields.get("claimed_amount"))
        amount = determine_claimed_amount(text, submitted)
        claim = Claim(
            claim_id=_new_id("clm"),
            text=text,
            source_format=document.source_format,
            filename=filename,
            extraction_status=ExtractionStatus.PENDING,
            claimed_amount=amount.amount,
            amount_source=amount.source,
            items=parse_items(text),
            created_at=self._clock(),
        )
        self._repository.save_claim(claim)
        self._log_submitted(claim)
        self._log_stored(claim)
        return self._try_extract_claim(claim)

    def ensure_policy_extracted(self, policy: Policy) -> Policy:
        """Retry pending, failed or legacy extraction; ModelUnavailableError propagates.

        A READY policy without the current extraction version was never verified against the
        source, so it is extracted again from the unchanged text before anything can use it.
        """
        if (
            policy.extraction_status is ExtractionStatus.READY
            and policy.extraction_version == CURRENT_EXTRACTION_VERSION
        ):
            return policy
        return self._extract_policy(policy)

    def ensure_claim_extracted(self, claim: Claim) -> Claim:
        if claim.extraction_status is ExtractionStatus.READY:
            return claim
        return self._extract_claim(claim)

    def _try_extract_policy(self, policy: Policy) -> Policy:
        try:
            return self._extract_policy(policy)
        except ModelContextLimitError as error:
            updated = policy.model_copy(
                update={
                    "extraction_status": ExtractionStatus.FAILED,
                    "extraction_error": str(error),
                    "extracted_at": self._clock(),
                    "clauses": [],
                    "extraction_version": None,
                }
            )
            self._repository.update_policy(updated)
            self._log_stored(updated)
            return updated
        except ModelUnavailableError:
            return policy

    def _try_extract_claim(self, claim: Claim) -> Claim:
        try:
            return self._extract_claim(claim)
        except ModelContextLimitError as error:
            updated = claim.model_copy(
                update={
                    "extraction_status": ExtractionStatus.FAILED,
                    "extraction_error": str(error),
                    "extracted_at": self._clock(),
                }
            )
            self._repository.update_claim(updated)
            self._log_stored(updated)
            return updated
        except ModelUnavailableError:
            return claim

    def _extract_policy(self, policy: Policy) -> Policy:
        now = self._clock()
        with document_debug_context(self._debug_documents, "policy", policy.policy_id):
            try:
                extraction = self._reasoner.extract_policy(policy.text)
                if self._debug_documents:
                    with suppress(Exception):
                        document_debug_event(
                            "extraction_returned", data=extraction.model_dump(mode="json")
                        )
                updated = apply_policy_extraction(policy, extraction, now)
            except InvalidModelOutputError as error:
                document_debug_event("extraction_status", status="failed")
                updated = policy.model_copy(
                    update={
                        "extraction_status": ExtractionStatus.FAILED,
                        "extraction_error": str(error),
                        "extracted_at": now,
                        "clauses": [],
                        "extraction_version": None,
                    }
                )
            except ModelUnavailableError:
                document_debug_event("extraction_status", status="unavailable")
                raise
            self._repository.update_policy(updated)
            self._log_stored(updated)
            return updated

    def _extract_claim(self, claim: Claim) -> Claim:
        now = self._clock()
        with document_debug_context(self._debug_documents, "claim", claim.claim_id):
            try:
                extraction = self._reasoner.extract_claim(claim.text)
                if self._debug_documents:
                    with suppress(Exception):
                        document_debug_event(
                            "extraction_returned", data=extraction.model_dump(mode="json")
                        )
                updated = apply_claim_extraction(claim, extraction, now)
            except InvalidModelOutputError as error:
                document_debug_event("extraction_status", status="failed")
                updated = claim.model_copy(
                    update={
                        "extraction_status": ExtractionStatus.FAILED,
                        "extraction_error": str(error),
                        "extracted_at": now,
                    }
                )
            except ModelUnavailableError:
                document_debug_event("extraction_status", status="unavailable")
                raise
            self._repository.update_claim(updated)
            self._log_stored(updated)
            return updated
