import re
from pathlib import Path

SRC = Path(__file__).parents[2] / "src" / "claim_validator"


def test_nothing_under_the_api_package_can_reach_the_cli_tools_or_delete_data() -> None:
    forbidden = re.compile(r"claim_validator\.cli|RemovalScope|\.remove\(|DELETE\s+FROM", re.I)

    offenders = [
        path.name for path in (SRC / "api").rglob("*.py") if forbidden.search(path.read_text())
    ]

    assert offenders == []


def test_the_cli_tools_are_not_imported_by_the_service_packages() -> None:
    importers = [
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if "cli" not in path.relative_to(SRC).parts
        and re.search(r"claim_validator\.cli", path.read_text())
    ]

    assert importers == []
