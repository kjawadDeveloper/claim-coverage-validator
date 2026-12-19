from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from claim_validator.documents import ReadResult
from claim_validator.ingestion.service import IngestionService
from claim_validator.ingestion.validation import InputError
from claim_validator.models import (
    CURRENT_EXTRACTION_VERSION,
    AmountSource,
    ExtractionStatus,
    Policy,
    SourceFormat,
)
from claim_validator.reasoning.base import InvalidModelOutputError, ModelUnavailableError
from claim_validator.schemas import (
    ClaimExtraction,
    ClaimIdentification,
    IncidentOverview,
    PolicyExtraction,
    PolicyholderDetails,
    PolicyIdentification,
)
from claim_validator.storage import SqliteRepository
from tests.conftest import fixture_text
from tests.factories import ready_policy
from tests.fakes import FakeReasoner
from tests.scripted_policy import scripted_extraction

NOW = datetime(2026, 2, 2, tzinfo=UTC)
POLICY_TEXT = fixture_text("policy_homeowner.md")
CLAIM_TEXT = fixture_text("claim_covered.txt")


def policy_doc(text: str = POLICY_TEXT, **fields: object) -> ReadResult:
    return ReadResult(text=text, source_format=SourceFormat.MARKDOWN, fields=dict(fields))


def claim_doc(text: str = CLAIM_TEXT, **fields: object) -> ReadResult:
    return ReadResult(text=text, source_format=SourceFormat.PLAIN, fields=dict(fields))


def make_service(
    tmp_path: Path, reasoner: FakeReasoner
) -> tuple[IngestionService, SqliteRepository]:
    repo = SqliteRepository(tmp_path / "db.sqlite")
    return IngestionService(repo, reasoner, clock=lambda: NOW), repo


def good_policy_extraction() -> PolicyExtraction:
    return scripted_extraction(POLICY_TEXT).model_copy(
        update={
            "policyholder": PolicyholderDetails(name="Maria Alvarez"),
            "identification": PolicyIdentification(period="1 January 2026 to 31 December 2026"),
        }
    )


def test_policy_is_stored_then_extracted_and_ready(tmp_path: Path) -> None:
    service, repo = make_service(tmp_path, FakeReasoner(policy=good_policy_extraction()))

    policy = service.ingest_policy(policy_doc(), filename="home.md")

    stored = repo.get_policy(policy.policy_id)
    assert stored == policy
    assert policy.extraction_status is ExtractionStatus.READY
    assert policy.text == POLICY_TEXT
    assert policy.filename == "home.md"
    assert policy.holder == "Maria Alvarez"
    assert policy.period_start == date(2026, 1, 1)
    flagged = {c.clause_id for c in policy.clauses if c.keyword_flag}
    assert "coverage" in flagged  # the inline "unless" exception


def test_policy_stays_pending_when_the_model_is_down(tmp_path: Path) -> None:
    service, repo = make_service(tmp_path, FakeReasoner(policy=ModelUnavailableError("down")))

    policy = service.ingest_policy(policy_doc(), filename=None)

    assert policy.extraction_status is ExtractionStatus.PENDING
    stored = repo.get_policy(policy.policy_id)
    assert stored is not None and stored.extraction_status is ExtractionStatus.PENDING


def test_policy_fails_when_the_model_output_is_unusable(tmp_path: Path) -> None:
    service, _ = make_service(tmp_path, FakeReasoner(policy=InvalidModelOutputError("garbage")))

    policy = service.ingest_policy(policy_doc(), filename=None)

    assert policy.extraction_status is ExtractionStatus.FAILED
    assert policy.extraction_error == "garbage"


def test_policy_name_comes_from_json_fields_and_is_validated(tmp_path: Path) -> None:

    service, _ = make_service(tmp_path, FakeReasoner())

    assert service.ingest_policy(policy_doc(name="Home"), filename=None).name == "Home"
    with pytest.raises(InputError):
        service.ingest_policy(policy_doc(name="n" * 201), filename=None)


def test_invalid_input_is_not_stored(tmp_path: Path) -> None:

    service, repo = make_service(tmp_path, FakeReasoner())

    with pytest.raises(InputError):
        service.ingest_policy(policy_doc(text="   "), filename=None)

    assert repo.list_policies() == []


def test_claim_amount_and_items_are_determined_in_code_at_ingestion(tmp_path: Path) -> None:
    reasoner = FakeReasoner(claim=ModelUnavailableError("down"))
    service, _ = make_service(tmp_path, reasoner)

    claim = service.ingest_claim(claim_doc(), filename=None)

    assert claim.extraction_status is ExtractionStatus.PENDING
    assert (claim.claimed_amount, claim.amount_source) == (
        Decimal("4200.00"),
        AmountSource.LABELLED_FIELD,
    )


def test_claim_is_extracted_and_ready(tmp_path: Path) -> None:
    extraction = ClaimExtraction(
        identification=ClaimIdentification(policy_holder="Maria Alvarez"),
        incident=IncidentOverview(incident_date="10 March 2026"),
    )
    service, _ = make_service(tmp_path, FakeReasoner(claim=extraction))

    claim = service.ingest_claim(claim_doc(), filename=None)

    assert claim.extraction_status is ExtractionStatus.READY
    assert claim.claimant == "Maria Alvarez"
    assert claim.incident_date == date(2026, 3, 10)


def test_submitted_amount_wins_and_is_validated(tmp_path: Path) -> None:

    service, _ = make_service(tmp_path, FakeReasoner())

    claim = service.ingest_claim(claim_doc(claimed_amount="99.50"), filename=None)

    assert (claim.claimed_amount, claim.amount_source) == (Decimal("99.50"), AmountSource.SUBMITTED)
    with pytest.raises(InputError):
        service.ingest_claim(claim_doc(claimed_amount="-1"), filename=None)


def test_pending_documents_are_retried_and_ready_ones_are_left_alone(tmp_path: Path) -> None:
    reasoner = FakeReasoner(policy=ModelUnavailableError("down"))
    service, repo = make_service(tmp_path, reasoner)
    pending = service.ingest_policy(policy_doc(), filename=None)

    reasoner.policy = good_policy_extraction()
    ready = service.ensure_policy_extracted(pending)

    assert ready.extraction_status is ExtractionStatus.READY
    stored = repo.get_policy(pending.policy_id)
    assert stored is not None and stored.holder == "Maria Alvarez"
    calls = reasoner.policy_calls
    assert service.ensure_policy_extracted(ready) == ready
    assert reasoner.policy_calls == calls


def test_retry_with_the_model_still_down_raises(tmp_path: Path) -> None:
    reasoner = FakeReasoner(claim=ModelUnavailableError("down"))
    service, _ = make_service(tmp_path, reasoner)
    pending = service.ingest_claim(claim_doc(), filename=None)

    with pytest.raises(ModelUnavailableError):
        service.ensure_claim_extracted(pending)


def test_failed_documents_are_retried_too(tmp_path: Path) -> None:
    reasoner = FakeReasoner(claim=InvalidModelOutputError("garbage"))
    service, _ = make_service(tmp_path, reasoner)
    failed = service.ingest_claim(claim_doc(), filename=None)
    assert failed.extraction_status is ExtractionStatus.FAILED

    reasoner.claim = ClaimExtraction(
        identification=ClaimIdentification(policy_holder="Maria Alvarez")
    )
    retried = service.ensure_claim_extracted(failed)

    assert retried.extraction_status is ExtractionStatus.READY
    assert retried.extraction_error is None


def legacy_ready_policy() -> Policy:
    return ready_policy(POLICY_TEXT).model_copy(update={"extraction_version": None})


def test_a_legacy_ready_policy_is_re_extracted_from_unchanged_source(tmp_path: Path) -> None:
    reasoner = FakeReasoner(policy=good_policy_extraction())
    service, repo = make_service(tmp_path, reasoner)
    legacy = legacy_ready_policy()
    repo.save_policy(legacy)

    current = service.ensure_policy_extracted(legacy)

    assert reasoner.policy_calls == 1
    assert current.extraction_status is ExtractionStatus.READY
    assert current.extraction_version == CURRENT_EXTRACTION_VERSION
    assert current.text == legacy.text
    stored = repo.get_policy(legacy.policy_id)
    assert stored == current


def test_a_current_version_ready_policy_is_not_extracted_again(tmp_path: Path) -> None:
    reasoner = FakeReasoner(policy=good_policy_extraction())
    service, _ = make_service(tmp_path, reasoner)
    policy = service.ingest_policy(policy_doc(), filename=None)
    calls = reasoner.policy_calls

    assert service.ensure_policy_extracted(policy) == policy
    assert reasoner.policy_calls == calls


def test_invalid_re_extraction_never_leaves_stale_clauses_usable(tmp_path: Path) -> None:
    reasoner = FakeReasoner(policy=InvalidModelOutputError("extraction failed: invented"))
    service, repo = make_service(tmp_path, reasoner)
    legacy = legacy_ready_policy()
    repo.save_policy(legacy)

    failed = service.ensure_policy_extracted(legacy)

    assert failed.extraction_status is ExtractionStatus.FAILED
    assert failed.clauses == []
    assert failed.extraction_version is None
    assert failed.text == legacy.text
    stored = repo.get_policy(legacy.policy_id)
    assert stored is not None and stored.clauses == []


def test_unavailable_re_extraction_raises_and_the_record_stays_legacy(tmp_path: Path) -> None:
    reasoner = FakeReasoner(policy=ModelUnavailableError("down"))
    service, repo = make_service(tmp_path, reasoner)
    legacy = legacy_ready_policy()
    repo.save_policy(legacy)

    with pytest.raises(ModelUnavailableError):
        service.ensure_policy_extracted(legacy)

    stored = repo.get_policy(legacy.policy_id)
    assert stored is not None and stored.extraction_version is None
    reasoner.policy = good_policy_extraction()
    assert service.ensure_policy_extracted(stored).extraction_version == CURRENT_EXTRACTION_VERSION


def test_successful_extraction_stores_sections_without_changing_the_source(
    tmp_path: Path,
) -> None:
    text = "Invented Title\n\n1.1 We cover fire."
    extraction = PolicyExtraction(coverage="1.1 We cover fire.")
    service, repo = make_service(tmp_path, FakeReasoner(policy=extraction))

    policy = service.ingest_policy(policy_doc(text=text), filename=None)

    assert policy.text == text
    assert [c.clause_id for c in policy.clauses] == ["coverage"]
    assert policy.clauses[0].text == "1.1 We cover fire."
    assert policy.extraction_version == CURRENT_EXTRACTION_VERSION
    assert repo.get_policy(policy.policy_id) == policy


def test_an_extraction_whose_text_is_not_in_the_policy_stores_no_clauses(tmp_path: Path) -> None:
    extraction = PolicyExtraction(coverage="A clause nobody wrote.")
    service, _ = make_service(tmp_path, FakeReasoner(policy=extraction))

    policy = service.ingest_policy(policy_doc(), filename=None)

    assert policy.extraction_status is ExtractionStatus.FAILED
    assert policy.clauses == []
    assert policy.extraction_version is None
