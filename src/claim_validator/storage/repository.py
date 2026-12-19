import sqlite3
from contextlib import closing
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from claim_validator.models import Claim, ExtractionStatus, Policy

_SCHEMA = """
CREATE TABLE IF NOT EXISTS policies (
    id TEXT PRIMARY KEY,
    extraction_status TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY,
    extraction_status TEXT NOT NULL,
    data TEXT NOT NULL
);
"""


class RemovalScope(StrEnum):
    ALL = "all"
    POLICIES = "policies"
    CLAIMS = "claims"


@dataclass(frozen=True)
class RemovalCounts:
    policies: int
    claims: int


class Repository(Protocol):
    def save_policy(self, policy: Policy) -> None: ...
    def update_policy(self, policy: Policy) -> None: ...
    def get_policy(self, policy_id: str) -> Policy | None: ...
    def list_policies(self, status: ExtractionStatus | None = None) -> list[Policy]: ...
    def save_claim(self, claim: Claim) -> None: ...
    def update_claim(self, claim: Claim) -> None: ...
    def get_claim(self, claim_id: str) -> Claim | None: ...
    def list_claims(self, status: ExtractionStatus | None = None) -> list[Claim]: ...
    def count(self, scope: RemovalScope) -> RemovalCounts: ...
    def remove(self, scope: RemovalScope) -> RemovalCounts: ...


class SqliteRepository:
    """Stores each document as JSON; a connection is opened per call so threads never share one."""

    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path)

    def save_policy(self, policy: Policy) -> None:
        self._insert(
            "policies", policy.policy_id, policy.extraction_status, policy.model_dump_json()
        )

    def update_policy(self, policy: Policy) -> None:
        self._update(
            "policies", policy.policy_id, policy.extraction_status, policy.model_dump_json()
        )

    def get_policy(self, policy_id: str) -> Policy | None:
        raw = self._fetch_one("policies", policy_id)
        return None if raw is None else Policy.model_validate_json(raw)

    def list_policies(self, status: ExtractionStatus | None = None) -> list[Policy]:
        return [Policy.model_validate_json(raw) for raw in self._fetch_all("policies", status)]

    def save_claim(self, claim: Claim) -> None:
        self._insert("claims", claim.claim_id, claim.extraction_status, claim.model_dump_json())

    def update_claim(self, claim: Claim) -> None:
        self._update("claims", claim.claim_id, claim.extraction_status, claim.model_dump_json())

    def get_claim(self, claim_id: str) -> Claim | None:
        raw = self._fetch_one("claims", claim_id)
        return None if raw is None else Claim.model_validate_json(raw)

    def list_claims(self, status: ExtractionStatus | None = None) -> list[Claim]:
        return [Claim.model_validate_json(raw) for raw in self._fetch_all("claims", status)]

    def count(self, scope: RemovalScope) -> RemovalCounts:
        """Row counts without reading the documents, so data in an old format can be counted."""
        policies = self._count("policies") if scope is not RemovalScope.CLAIMS else 0
        claims = self._count("claims") if scope is not RemovalScope.POLICIES else 0
        return RemovalCounts(policies=policies, claims=claims)

    def remove(self, scope: RemovalScope) -> RemovalCounts:
        policies = self._delete_all("policies") if scope is not RemovalScope.CLAIMS else 0
        claims = self._delete_all("claims") if scope is not RemovalScope.POLICIES else 0
        return RemovalCounts(policies=policies, claims=claims)

    def _insert(self, table: str, doc_id: str, status: ExtractionStatus, data: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                f"INSERT INTO {table} (id, extraction_status, data) VALUES (?, ?, ?)",
                (doc_id, status.value, data),
            )

    def _update(self, table: str, doc_id: str, status: ExtractionStatus, data: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                f"UPDATE {table} SET extraction_status = ?, data = ? WHERE id = ?",
                (status.value, data, doc_id),
            )

    def _fetch_one(self, table: str, doc_id: str) -> str | None:
        with closing(self._connect()) as conn:
            row = conn.execute(f"SELECT data FROM {table} WHERE id = ?", (doc_id,)).fetchone()
        return None if row is None else str(row[0])

    def _fetch_all(self, table: str, status: ExtractionStatus | None) -> list[str]:
        query = f"SELECT data FROM {table}"
        params: tuple[str, ...] = ()
        if status is not None:
            query += " WHERE extraction_status = ?"
            params = (status.value,)
        with closing(self._connect()) as conn:
            return [str(row[0]) for row in conn.execute(query + " ORDER BY rowid", params)]

    def _count(self, table: str) -> int:
        with closing(self._connect()) as conn:
            return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

    def _delete_all(self, table: str) -> int:
        with closing(self._connect()) as conn, conn:
            return conn.execute(f"DELETE FROM {table}").rowcount
