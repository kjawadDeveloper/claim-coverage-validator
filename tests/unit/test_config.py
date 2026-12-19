from pathlib import Path

import pytest

from claim_validator.config import Settings


def test_defaults_when_environment_is_empty() -> None:
    settings = Settings.from_env({})

    assert settings.extract_model == settings.decision_model == settings.anthropic_model
    assert settings.anthropic_api_key is None
    assert settings.max_retries == 2
    assert settings.db_path == Path("./data/claims.db")
    assert settings.model_timeout == 300.0


@pytest.mark.parametrize("name", ["MODEL_MAX_RETRIES"])
def test_non_integer_numbers_are_rejected(name: str) -> None:
    with pytest.raises(ValueError, match=name):
        Settings.from_env({name: "many"})


def test_the_timeout_can_be_set_and_bad_values_are_rejected() -> None:
    with pytest.raises(ValueError, match="MODEL_TIMEOUT"):
        Settings.from_env({"MODEL_TIMEOUT": "soon"})
    assert Settings.from_env({"MODEL_TIMEOUT": "900"}).model_timeout == 900.0


def test_transient_backoff_settings_have_documented_defaults_and_overrides() -> None:
    defaults = Settings.from_env({})
    assert (
        getattr(defaults, "model_transient_retries", None),
        getattr(defaults, "model_backoff_base_seconds", None),
        getattr(defaults, "model_backoff_max_seconds", None),
    ) == (3, 0.5, 8.0)

    configured = Settings.from_env(
        {
            "MODEL_TRANSIENT_RETRIES": "4",
            "MODEL_BACKOFF_BASE_SECONDS": "0.25",
            "MODEL_BACKOFF_MAX_SECONDS": "5",
        }
    )
    assert (
        getattr(configured, "model_transient_retries", None),
        getattr(configured, "model_backoff_base_seconds", None),
        getattr(configured, "model_backoff_max_seconds", None),
    ) == (4, 0.25, 5.0)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MODEL_TRANSIENT_RETRIES", "-1"),
        ("MODEL_BACKOFF_BASE_SECONDS", "0"),
        ("MODEL_BACKOFF_MAX_SECONDS", "nan"),
    ],
)
def test_invalid_transient_backoff_settings_are_rejected(name: str, value: str) -> None:
    with pytest.raises(ValueError, match=name):
        Settings.from_env({name: value})
