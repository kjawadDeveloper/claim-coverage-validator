from pathlib import Path

import pytest

from claim_validator.api.main import create_default_app


def test_the_default_app_is_built_from_the_environment_and_exposes_three_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAIM_DB_PATH", str(tmp_path / "claims.db"))
    monkeypatch.setenv("ANTHROPIC_EXTRACT_MODEL", "tiny")
    monkeypatch.setenv("ANTHROPIC_DECISION_MODEL", "big")

    app = create_default_app()

    assert set(app.openapi()["paths"]) == {"/policies", "/claims", "/validate"}
    assert app.state.settings.extract_model == "tiny"
    assert app.state.settings.decision_model == "big"
    assert (tmp_path / "claims.db").exists()
