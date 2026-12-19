import importlib.util
from pathlib import Path
from types import ModuleType

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "quick_run.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("quick_run", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


quick_run = _load()


def test_env_file_skips_comments_blanks_and_empty_values(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("# comment\n\nMODEL_PROVIDER=anthropic\nANTHROPIC_API_KEY=\nCLAIM='x y'\n")
    assert quick_run.read_env_file(env_file) == {"MODEL_PROVIDER": "anthropic", "CLAIM": "x y"}


def test_missing_env_file_gives_no_values(tmp_path: Path) -> None:
    assert quick_run.read_env_file(tmp_path / "missing") == {}


def test_variables_already_set_win_over_the_env_file() -> None:
    merged = quick_run.build_environment({"A": "file", "B": "file"}, {"A": "shell"})
    assert merged == {"A": "shell", "B": "file"}


def test_api_command_uses_the_app_factory_and_ports() -> None:
    command = quick_run.api_command("127.0.0.1", 9000)
    assert "claim_validator.api.main:create_default_app" in command
    assert "--factory" in command
    assert command[command.index("--port") + 1] == "9000"


def test_ui_command_points_at_the_ui_app_and_port() -> None:
    command = quick_run.ui_command("127.0.0.1", 9501)
    assert command[command.index("--server.port") + 1] == "9501"
    assert any(part.endswith("ui/app.py") for part in command)
