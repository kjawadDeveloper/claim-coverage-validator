from pathlib import Path

from claim_validator.cli.extract import main
from claim_validator.documents import ReadResult
from claim_validator.ingestion.service import IngestionService
from claim_validator.models import ExtractionStatus, SourceFormat
from claim_validator.reasoning.base import InvalidModelOutputError, ModelUnavailableError
from claim_validator.schemas import ClaimExtraction, ClaimIdentification, PolicyholderDetails
from claim_validator.storage import SqliteRepository
from tests.conftest import fixture_text
from tests.fakes import FakeReasoner
from tests.scripted_policy import scripted_extraction

POLICY = ReadResult(fixture_text("policy_homeowner.md"), SourceFormat.MARKDOWN)
CLAIM = ReadResult(fixture_text("claim_covered.txt"), SourceFormat.PLAIN)


def setup(tmp_path: Path) -> tuple[SqliteRepository, str, str, str]:
    repo = SqliteRepository(tmp_path / "claims.db")
    down = FakeReasoner(policy=ModelUnavailableError("down"), claim=ModelUnavailableError("down"))
    service = IngestionService(repo, down)
    first = service.ingest_policy(POLICY, filename=None)
    claim = service.ingest_claim(CLAIM, filename=None)
    failing = IngestionService(repo, FakeReasoner(policy=InvalidModelOutputError("garbage")))
    second = failing.ingest_policy(POLICY, filename=None)
    assert first.extraction_status is ExtractionStatus.PENDING
    assert second.extraction_status is ExtractionStatus.FAILED
    return repo, first.policy_id, second.policy_id, claim.claim_id


class Console:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def out(self, line: str) -> None:
        self.lines.append(line)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def run(argv: list[str], tmp_path: Path, reasoner: FakeReasoner, console: Console) -> int:
    return main(
        argv, env={"CLAIM_DB_PATH": str(tmp_path / "claims.db")}, reasoner=reasoner, out=console.out
    )


def good() -> FakeReasoner:
    return FakeReasoner(
        policy=scripted_extraction(fixture_text("policy_homeowner.md")).model_copy(
            update={"policyholder": PolicyholderDetails(name="Maria Alvarez")}
        ),
        claim=ClaimExtraction(identification=ClaimIdentification(policy_holder="Maria Alvarez")),
    )


def test_pending_and_failed_documents_are_retried_and_reported(tmp_path: Path) -> None:
    repo, pending_policy, failed_policy, claim = setup(tmp_path)
    console = Console()

    code = run([], tmp_path, good(), console)

    assert code == 0
    for policy_id in (pending_policy, failed_policy):
        stored = repo.get_policy(policy_id)
        assert stored is not None and stored.extraction_status is ExtractionStatus.READY
    stored_claim = repo.get_claim(claim)
    assert stored_claim is not None and stored_claim.extraction_status is ExtractionStatus.READY
    assert f"policy {pending_policy}: ready" in console.text
    assert f"claim {claim}: ready" in console.text
    assert "3 ready" in console.text


def test_ready_documents_are_not_touched(tmp_path: Path) -> None:
    setup(tmp_path)
    reasoner = good()
    run([], tmp_path, reasoner, Console())
    calls = (reasoner.policy_calls, reasoner.claim_calls)

    run([], tmp_path, reasoner, Console())

    assert (reasoner.policy_calls, reasoner.claim_calls) == calls


def test_scope_and_id_limit_what_is_retried(tmp_path: Path) -> None:
    repo, pending_policy, failed_policy, _ = setup(tmp_path)

    run(["--claims"], tmp_path, good(), Console())
    after_claims = repo.get_policy(pending_policy)
    assert after_claims is not None and after_claims.extraction_status is ExtractionStatus.PENDING

    run(["--id", failed_policy], tmp_path, good(), Console())
    one = repo.get_policy(failed_policy)
    other = repo.get_policy(pending_policy)
    assert one is not None and one.extraction_status is ExtractionStatus.READY
    assert other is not None and other.extraction_status is ExtractionStatus.PENDING


def test_an_unknown_id_is_a_usage_error(tmp_path: Path) -> None:
    setup(tmp_path)
    console = Console()

    assert run(["--id", "pol_nope"], tmp_path, good(), console) == 2
    assert "No document with id" in console.text


def test_failures_are_reported_but_not_fatal(tmp_path: Path) -> None:
    repo, pending_policy, _, _ = setup(tmp_path)
    console = Console()

    code = run(
        ["--policies"], tmp_path, FakeReasoner(policy=InvalidModelOutputError("bad")), console
    )

    assert code == 0
    assert "failed" in console.text and "bad" in console.text
    stored = repo.get_policy(pending_policy)
    assert stored is not None and stored.extraction_status is ExtractionStatus.FAILED


def test_an_unreachable_model_exits_3_and_leaves_documents_pending(tmp_path: Path) -> None:
    repo, pending_policy, _, _ = setup(tmp_path)
    console = Console()
    down = FakeReasoner(policy=ModelUnavailableError("down"), claim=ModelUnavailableError("down"))

    code = run([], tmp_path, down, console)

    assert code == 3
    assert "unreachable" in console.text.lower()
    stored = repo.get_policy(pending_policy)
    assert stored is not None and stored.extraction_status is ExtractionStatus.PENDING
