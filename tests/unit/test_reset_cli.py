from pathlib import Path

import pytest

from claim_validator.cli.reset import main
from claim_validator.models import Claim, ExtractionStatus, SourceFormat
from claim_validator.storage import SqliteRepository
from tests.factories import NOW, ready_policy


@pytest.fixture
def db(tmp_path: Path) -> tuple[Path, SqliteRepository]:
    path = tmp_path / "claims.db"
    repo = SqliteRepository(path)
    for n in (1, 2, 3):
        repo.save_policy(ready_policy(policy_id=f"pol_{n}"))
    for n in (1, 2):
        repo.save_claim(
            Claim(
                claim_id=f"clm_{n}",
                text="A pipe burst.",
                source_format=SourceFormat.PLAIN,
                extraction_status=ExtractionStatus.PENDING,
                created_at=NOW,
            )
        )
    return path, repo


class Console:
    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.lines: list[str] = []
        self.prompts: list[str] = []

    def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.answers.pop(0)

    def out(self, line: str) -> None:
        self.lines.append(line)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def run(argv: list[str], path: Path, console: Console) -> int:
    return main(argv, env={"CLAIM_DB_PATH": str(path)}, ask=console.ask, out=console.out)


def test_yes_flag_removes_everything_and_prints_what_was_removed(
    db: tuple[Path, SqliteRepository],
) -> None:
    path, repo = db
    console = Console()

    code = run(["--all", "--yes"], path, console)

    assert code == 0
    assert "Removed 3 policies, 2 claims" in console.text
    assert repo.list_policies() == [] and repo.list_claims() == []
    assert console.prompts == []


def test_without_yes_it_asks_and_only_y_proceeds(db: tuple[Path, SqliteRepository]) -> None:
    path, repo = db
    console = Console("y")

    assert run(["--claims"], path, console) == 0

    assert "2 claims" in console.text and "Proceed?" in console.prompts[0]
    assert repo.list_claims() == [] and len(repo.list_policies()) == 3


@pytest.mark.parametrize("answer", ["", "n", "no", "yes please"])
def test_any_other_answer_aborts_and_removes_nothing(
    db: tuple[Path, SqliteRepository], answer: str
) -> None:
    path, repo = db
    console = Console(answer)

    code = run(["--all"], path, console)

    assert code == 1
    assert "Aborted" in console.text
    assert len(repo.list_policies()) == 3 and len(repo.list_claims()) == 2


def test_policies_only_leaves_claims_alone(db: tuple[Path, SqliteRepository]) -> None:
    path, repo = db
    console = Console()

    assert run(["--policies", "--yes"], path, console) == 0

    assert "Removed 3 policies, 0 claims" in console.text
    assert len(repo.list_claims()) == 2


def test_exactly_one_scope_is_required(db: tuple[Path, SqliteRepository]) -> None:
    path, _ = db
    for argv in ([], ["--all", "--claims"], ["--yes"]):
        with pytest.raises(SystemExit) as info:
            run(argv, path, Console())
        assert info.value.code == 2


def test_a_missing_database_is_not_created(tmp_path: Path) -> None:
    path = tmp_path / "nowhere" / "claims.db"
    console = Console()

    assert run(["--all", "--yes"], path, console) == 0

    assert "nothing to remove" in console.text.lower()
    assert not path.exists() and not path.parent.exists()
