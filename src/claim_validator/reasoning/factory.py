from claim_validator.config import Settings
from claim_validator.reasoning.anthropic_client import AnthropicClient
from claim_validator.reasoning.base import CoverageReasoner
from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner


def build_reasoner(settings: Settings) -> CoverageReasoner:
    """Build DSPy with one Anthropic client per role: extraction and decision."""

    def client(model: str) -> AnthropicClient:
        return AnthropicClient(
            settings.anthropic_api_key,
            model,
            timeout=settings.model_timeout,
            transient_retries=settings.model_transient_retries,
            backoff_base_seconds=settings.model_backoff_base_seconds,
            backoff_max_seconds=settings.model_backoff_max_seconds,
        )

    return DspyCoverageReasoner(
        client(settings.extract_model),
        client(settings.decision_model),
        max_retries=settings.max_retries,
    )
