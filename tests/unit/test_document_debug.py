import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from claim_validator.cli.extract import main
from claim_validator.config import Settings
from claim_validator.documents import ReadResult
from claim_validator.ingestion.service import IngestionService
from claim_validator.logging_setup import document_debug_context, document_debug_event
from claim_validator.models import Claim, SourceFormat
from claim_validator.reasoning.base import InvalidModelOutputError, ModelUnavailableError
from claim_validator.schemas import ClaimExtraction, ClaimIdentification
from claim_validator.storage import SqliteRepository
from tests.fakes import FakeReasoner


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, False),
        ("TRUE", True),
        ("1", True),
        ("yes", True),
        ("on", True),
        ("False", False),
        ("0", False),
        ("no", False),
        ("off", False),
    ],
)
def test_document_debug_setting_is_explicit(raw: str | None, expected: bool) -> None:
    env = {} if raw is None else {"CLAIM_DEBUG_DOCUMENTS": raw}
    assert Settings.from_env(env).debug_documents is expected


def test_invalid_debug_setting_does_not_echo_value() -> None:
    with pytest.raises(ValueError) as error:
        Settings.from_env({"CLAIM_DEBUG_DOCUMENTS": "secret-value"})
    assert "secret-value" not in str(error.value)


def test_diagnostic_context_is_opt_in_and_resets(caplog: pytest.LogCaptureFixture) -> None:

    with caplog.at_level(logging.INFO, logger="claim_validator"):
        with document_debug_context(False, "claim", "clm_hidden"):
            document_debug_event("document_submitted", data="hidden synthetic text")
        with pytest.raises(RuntimeError), document_debug_context(True, "claim", "clm_visible"):
            document_debug_event("document_submitted", data="visible synthetic text")
            raise RuntimeError("test")
        document_debug_event("document_submitted", data="outside context")

    records = [r for r in caplog.records if r.getMessage() == "document_submitted"]
    assert len(records) == 1
    assert records[0].fields == {  # type: ignore[attr-defined]
        "entity": "claim",
        "document_id": "clm_visible",
        "data": "visible synthetic text",
    }


def test_diagnostic_context_does_not_leak_between_threads(caplog: pytest.LogCaptureFixture) -> None:

    def emit(document_id: str) -> None:
        with document_debug_context(True, "claim", document_id):
            document_debug_event("thread_test", data=document_id)

    with (
        caplog.at_level(logging.INFO, logger="claim_validator"),
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        list(pool.map(emit, ["clm_one", "clm_two"]))
    records = [r.fields for r in caplog.records if r.getMessage() == "thread_test"]  # type: ignore[attr-defined]
    assert {(r["document_id"], r["data"]) for r in records} == {
        ("clm_one", "clm_one"),
        ("clm_two", "clm_two"),
    }


@pytest.mark.parametrize("enabled", [False, True])
def test_claim_debug_tracks_extraction_and_storage(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, enabled: bool
) -> None:

    repo = SqliteRepository(tmp_path / "claims.db")
    reasoner = FakeReasoner(
        claim=ClaimExtraction(identification=ClaimIdentification(policy_holder="Invented Other"))
    )
    service = IngestionService(repo, reasoner, debug_documents=enabled)
    with caplog.at_level(logging.INFO, logger="claim_validator"):
        claim = service.ingest_claim(
            ReadResult("Claimant: Synthetic Person", SourceFormat.PLAIN), filename=None
        )
    records = [r for r in caplog.records if r.name == "claim_validator.document_debug"]
    if not enabled:
        assert records == []
        assert "Synthetic Person" not in caplog.text
        return
    events = [(r.getMessage(), r.fields) for r in records]  # type: ignore[attr-defined]
    assert all(fields["document_id"] == claim.claim_id for _, fields in events)
    assert any(
        event == "document_submitted" and "Synthetic Person" in str(fields["data"])
        for event, fields in events
    )
    returned = next(fields for event, fields in events if event == "extraction_returned")
    assert returned["data"]["identification"]["policy_holder"] == "Invented Other"
    stored = [fields for event, fields in events if event == "document_stored"]
    assert [entry["status"] for entry in stored] == ["pending", "ready"]
    assert stored[-1]["data"]["claimant"] is None
    assert "claimant" in stored[-1]["data"]["dropped_fields"]
    assert repo.get_claim(claim.claim_id) == claim


def test_failed_insert_does_not_log_success(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:

    class FailingRepository(SqliteRepository):
        def save_claim(self, claim: Claim) -> None:
            raise RuntimeError("write failed")

    service = IngestionService(
        FailingRepository(tmp_path / "claims.db"), FakeReasoner(), debug_documents=True
    )
    with caplog.at_level(logging.INFO, logger="claim_validator"), pytest.raises(RuntimeError):
        service.ingest_claim(ReadResult("Synthetic claim", SourceFormat.PLAIN), filename=None)
    assert not any(
        r.getMessage() in {"document_submitted", "document_stored"} for r in caplog.records
    )


def test_failed_storage_does_not_log_success(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:

    class FailingRepository(SqliteRepository):
        def update_claim(self, claim: object) -> None:
            raise RuntimeError("write failed")

    repo = FailingRepository(tmp_path / "claims.db")
    service = IngestionService(repo, FakeReasoner(), debug_documents=True)
    with caplog.at_level(logging.INFO, logger="claim_validator"), pytest.raises(RuntimeError):
        service.ingest_claim(ReadResult("Synthetic claim", SourceFormat.PLAIN), filename=None)
    stored = [r.fields for r in caplog.records if r.getMessage() == "document_stored"]  # type: ignore[attr-defined]
    assert [entry["status"] for entry in stored] == ["pending"]


def test_unavailable_model_keeps_pending_and_does_not_log_error_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:

    service = IngestionService(
        SqliteRepository(tmp_path / "claims.db"),
        FakeReasoner(claim=ModelUnavailableError("secret-error")),
        debug_documents=True,
    )
    with caplog.at_level(logging.INFO, logger="claim_validator"):
        claim = service.ingest_claim(
            ReadResult("Synthetic claim", SourceFormat.PLAIN), filename=None
        )
    assert claim.extraction_status.value == "pending"
    events = [(r.getMessage(), r.fields) for r in caplog.records if hasattr(r, "fields")]  # type: ignore[attr-defined]
    assert any(
        name == "extraction_status" and fields["status"] == "unavailable" for name, fields in events
    )
    assert "secret-error" not in json.dumps(events, default=str)


def test_broken_diagnostic_handler_does_not_break_ingestion(tmp_path: Path) -> None:

    class BrokenHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            raise RuntimeError("logging failed")

    logger = logging.getLogger("claim_validator.document_debug")
    handler = BrokenHandler()
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        service = IngestionService(
            SqliteRepository(tmp_path / "claims.db"), FakeReasoner(), debug_documents=True
        )
        claim = service.ingest_claim(
            ReadResult("Synthetic claim", SourceFormat.PLAIN), filename=None
        )
        assert claim.extraction_status.value == "ready"
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)


def test_failed_extraction_does_not_log_error_message(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:

    service = IngestionService(
        SqliteRepository(tmp_path / "claims.db"),
        FakeReasoner(claim=InvalidModelOutputError("secret-error")),
        debug_documents=True,
    )
    with caplog.at_level(logging.INFO, logger="claim_validator"):
        claim = service.ingest_claim(
            ReadResult("Synthetic claim", SourceFormat.PLAIN), filename=None
        )
    assert claim.extraction_status.value == "failed"
    events = [(r.getMessage(), r.fields) for r in caplog.records if hasattr(r, "fields")]  # type: ignore[attr-defined]
    assert "secret-error" not in json.dumps(events, default=str)
    assert any(
        name == "document_stored" and fields["status"] == "failed" for name, fields in events
    )


def test_cli_switch_traces_retry(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:

    path = tmp_path / "claims.db"
    pending = IngestionService(
        SqliteRepository(path), FakeReasoner(claim=ModelUnavailableError("down"))
    ).ingest_claim(ReadResult("Claimant: Synthetic Person", SourceFormat.PLAIN), filename=None)
    with caplog.at_level(logging.INFO, logger="claim_validator"):
        code = main(
            ["--claims"],
            env={"CLAIM_DB_PATH": str(path), "CLAIM_DEBUG_DOCUMENTS": "true"},
            reasoner=FakeReasoner(
                claim=ClaimExtraction(
                    identification=ClaimIdentification(policy_holder="Synthetic Person")
                )
            ),
            out=lambda _: None,
        )
    assert code == 0
    events = [(r.getMessage(), r.fields) for r in caplog.records if hasattr(r, "fields")]  # type: ignore[attr-defined]
    assert any(
        name == "document_stored"
        and fields["document_id"] == pending.claim_id
        and fields["status"] == "ready"
        for name, fields in events
    )
