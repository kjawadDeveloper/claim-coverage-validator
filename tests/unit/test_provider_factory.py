from claim_validator.config import Settings
from claim_validator.reasoning.anthropic_client import AnthropicClient
from claim_validator.reasoning.factory import build_reasoner


def test_the_factory_builds_one_client_per_role_with_role_models() -> None:
    settings = Settings.from_env(
        {
            "ANTHROPIC_API_KEY": "sk-test-not-real",
            "ANTHROPIC_MODEL": "claude-default",
            "ANTHROPIC_EXTRACT_MODEL": "claude-small",
            "ANTHROPIC_DECISION_MODEL": "claude-large",
        }
    )

    reasoner = build_reasoner(settings)

    extract_client = reasoner._extract_client  # type: ignore[attr-defined]
    decision_client = reasoner._decision_client  # type: ignore[attr-defined]
    assert isinstance(extract_client, AnthropicClient)
    assert isinstance(decision_client, AnthropicClient)
    assert extract_client._model == "claude-small"
    assert decision_client._model == "claude-large"
