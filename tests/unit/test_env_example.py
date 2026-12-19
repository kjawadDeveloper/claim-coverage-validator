import ast
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[2]


def settings_variable_names() -> set[str]:
    source = (ROOT / "src/claim_validator/config.py").read_text()
    tree = ast.parse(source)
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        first = node.args[0]
        if not isinstance(first, ast.Constant) or not isinstance(first.value, str):
            continue
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "values"
        ):
            names.add(first.value)
        elif (
            isinstance(node.func, ast.Name)
            and node.func.id.startswith("_read_")
            and len(node.args) > 1
            and isinstance(node.args[1], ast.Constant)
            and isinstance(node.args[1].value, str)
        ):
            names.add(node.args[1].value)
    return names


def contract_variable_names() -> set[str]:
    contract = (ROOT / "specs/001-claim-coverage-validator/contracts/cli.md").read_text()
    section = contract.split("## Environment variables", 1)[1]
    return set(re.findall(r"`([A-Z][A-Z0-9_]+)`", section))


def env_example_rows() -> tuple[dict[str, str], list[str]]:
    example = ROOT / ".env.example"
    lines = example.read_text().splitlines() if example.exists() else []
    rows: dict[str, str] = {}
    for line in lines:
        if not line or line.lstrip().startswith("#"):
            continue
        name, value = line.split("=", 1)
        rows[name] = value
    return rows, lines


def test_env_example_covers_settings_and_cli_contract_variables() -> None:
    rows, _ = env_example_rows()

    assert settings_variable_names() | contract_variable_names() <= set(rows)


def test_env_example_has_a_comment_for_each_setting_and_no_real_key() -> None:
    rows, lines = env_example_rows()
    secret_patterns = [r"sk-ant-[A-Za-z0-9_-]{16,}", r"sk-[A-Za-z0-9_-]{24,}"]

    for name, value in rows.items():
        index = lines.index(f"{name}={value}")
        assert index > 0 and lines[index - 1].startswith("# ")
        assert not any(re.search(pattern, value) for pattern in secret_patterns)
    assert rows["ANTHROPIC_API_KEY"] == ""


def test_real_env_is_ignored_but_example_env_is_trackable() -> None:
    real_env = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=ROOT, check=False)
    example_env = subprocess.run(
        ["git", "check-ignore", "-q", ".env.example"], cwd=ROOT, check=False
    )

    assert real_env.returncode == 0
    assert example_env.returncode == 1
