from claim_validator.config import Settings


def test_role_models_fall_back_to_the_default_model() -> None:
    settings = Settings.from_env(
        {
            "ANTHROPIC_API_KEY": "sk-test-not-real",
            "ANTHROPIC_MODEL": "claude-test-default",
            "ANTHROPIC_EXTRACT_MODEL": "claude-test-extract",
            "ANTHROPIC_DECISION_MODEL": "claude-test-decision",
        }
    )

    assert settings.extract_model == "claude-test-extract"
    assert settings.decision_model == "claude-test-decision"

    fallback = Settings.from_env({"ANTHROPIC_MODEL": "claude-test-default"})
    assert fallback.extract_model == fallback.decision_model == "claude-test-default"


def test_the_api_key_is_optional_and_excluded_from_repr_and_str() -> None:
    assert Settings.from_env({}).anthropic_api_key is None

    key = "sk-test-not-real"
    settings = Settings.from_env({"ANTHROPIC_API_KEY": key})

    assert settings.anthropic_api_key == key
    assert key not in repr(settings)
    assert key not in str(settings)
