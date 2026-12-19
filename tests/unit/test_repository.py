import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from claim_validator.models import (
    CURRENT_EXTRACTION_VERSION,
    Claim,
    Clause,
    ClauseKind,
    ExtractionStatus,
    Policy,
    SourceFormat,
)
from claim_validator.storage import RemovalScope, SqliteRepository
from claim_validator.storage.repository import RemovalCounts

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def make_policy(policy_id: str = "pol_1", text: str = "Line one.\n\tLine  two.") -> Policy:
    return Policy(
        policy_id=policy_id,
        text=text,
        source_format=SourceFormat.PLAIN,
        extraction_status=ExtractionStatus.PENDING,
        clauses=[Clause(clause_id="C1", kind=ClauseKind.OTHER, text=text)],
        created_at=NOW,
    )


def make_claim(claim_id: str = "clm_1") -> Claim:
    return Claim(
        claim_id=claim_id,
        text="A pipe burst.",
        source_format=SourceFormat.PLAIN,
        extraction_status=ExtractionStatus.PENDING,
        created_at=NOW,
    )


@pytest.fixture
def repo(tmp_path: Path) -> SqliteRepository:
    return SqliteRepository(tmp_path / "nested" / "claims.db")


def test_policy_round_trip_keeps_text_exactly(repo: SqliteRepository) -> None:
    policy = make_policy()
    repo.save_policy(policy)

    assert repo.get_policy("pol_1") == policy


def test_unknown_ids_return_none(repo: SqliteRepository) -> None:
    assert repo.get_policy("nope") is None
    assert repo.get_claim("nope") is None


def test_update_replaces_the_stored_document(repo: SqliteRepository) -> None:
    repo.save_claim(make_claim())
    ready = make_claim().model_copy(update={"extraction_status": ExtractionStatus.READY})

    repo.update_claim(ready)

    stored = repo.get_claim("clm_1")
    assert stored is not None
    assert stored.extraction_status is ExtractionStatus.READY


def test_list_by_status_only_returns_matching_documents(repo: SqliteRepository) -> None:
    repo.save_policy(make_policy("pol_1"))
    repo.save_policy(make_policy("pol_2"))
    repo.update_policy(
        make_policy("pol_2").model_copy(update={"extraction_status": ExtractionStatus.READY})
    )

    pending = repo.list_policies(ExtractionStatus.PENDING)

    assert [p.policy_id for p in pending] == ["pol_1"]
    assert len(repo.list_policies()) == 2


def test_removal_scopes_report_counts(repo: SqliteRepository) -> None:
    repo.save_policy(make_policy())
    repo.save_claim(make_claim("clm_1"))
    repo.save_claim(make_claim("clm_2"))

    only_claims = repo.remove(RemovalScope.CLAIMS)
    assert (only_claims.policies, only_claims.claims) == (0, 2)
    assert repo.get_policy("pol_1") is not None

    everything = repo.remove(RemovalScope.ALL)
    assert (everything.policies, everything.claims) == (1, 0)
    assert repo.get_policy("pol_1") is None


def test_data_survives_a_new_connection(tmp_path: Path) -> None:
    path = tmp_path / "claims.db"
    SqliteRepository(path).save_claim(make_claim())

    assert SqliteRepository(path).get_claim("clm_1") is not None


def test_extracted_clauses_round_trip_with_the_extraction_version(
    repo: SqliteRepository,
) -> None:
    text = "Invented Title\n\nWe cover fire."
    policy = make_policy(text=text).model_copy(
        update={
            "extraction_status": ExtractionStatus.READY,
            "extraction_version": CURRENT_EXTRACTION_VERSION,
            "clauses": [Clause(clause_id="C1", kind=ClauseKind.COVERAGE, text="We cover fire.")],
        }
    )
    repo.save_policy(policy)

    stored = repo.get_policy("pol_1")

    assert stored == policy
    assert stored is not None and stored.text == text
    assert [c.clause_id for c in stored.clauses] == ["C1"]
    assert stored.extraction_version == CURRENT_EXTRACTION_VERSION


def test_a_record_stored_before_the_new_fields_reads_back_as_unverified_legacy() -> None:
    legacy = json.loads(make_policy().model_dump_json())
    legacy["extraction_status"] = "ready"
    legacy.pop("extraction_version", None)

    policy = Policy.model_validate_json(json.dumps(legacy))

    assert policy.extraction_version is None
    assert policy.text == make_policy().text


def test_a_policy_is_never_current_without_the_verifier_version(repo: SqliteRepository) -> None:
    assert make_policy().extraction_version is None
    assert CURRENT_EXTRACTION_VERSION == 1


def test_rows_in_an_old_format_can_still_be_counted_and_removed(repo: SqliteRepository) -> None:
    repo.save_policy(make_policy())
    with closing(sqlite3.connect(repo._path)) as conn, conn:
        conn.execute("UPDATE policies SET data = json_set(data, '$.segmentation_version', 2)")

    assert repo.count(RemovalScope.ALL) == RemovalCounts(policies=1, claims=0)
    assert repo.remove(RemovalScope.ALL) == RemovalCounts(policies=1, claims=0)
