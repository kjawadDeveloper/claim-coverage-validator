import re
from pathlib import Path

SRC = Path(__file__).parents[2] / "src" / "claim_validator"
DSPY_IMPORT = re.compile(r"^\s*(?:import\s+dspy|from\s+dspy)\b", re.MULTILINE)
CODE_EXECUTION = re.compile(r"\b(?:CodeAct|PythonInterpreter|dspy\.Tool)\b")


def test_dspy_is_imported_by_exactly_one_module() -> None:
    importers = [
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if DSPY_IMPORT.search(path.read_text())
    ]

    assert importers == ["reasoning/dspy_reasoner.py"]


def test_the_reasoner_gives_the_model_no_code_execution_and_no_tools() -> None:
    source = (SRC / "reasoning" / "dspy_reasoner.py").read_text()

    assert CODE_EXECUTION.search(source) is None
    assert "tools=" not in source


def test_tests_never_import_dspy() -> None:
    tests = Path(__file__).parents[1]
    offenders = [
        p.name
        for p in tests.rglob("*.py")
        if p.name != "test_dspy_confined.py" and DSPY_IMPORT.search(p.read_text())
    ]

    assert offenders == []
