from collections.abc import Sequence
from typing import Protocol, TypedDict

from claim_validator.models import Claim, Policy
from claim_validator.schemas import (
    ClaimExtraction,
    PolicyExtraction,
    ReasonerInput,
    ReasonerOutput,
)


class ModelUnavailableError(Exception):
    """The model server cannot be reached or the configured model is missing."""


class ModelContextLimitError(ModelUnavailableError):
    """The selected provider rejected a request that exceeds its model context limit."""


class InvalidModelOutputError(Exception):
    """The model answered, but never produced output that passes schema validation."""


class ExtractionVerificationError(InvalidModelOutputError):
    """The model's policy sections could not be verified against the policy text."""


class ChatMessage(TypedDict):
    role: str
    content: str


class ModelClient(Protocol):
    def complete(self, messages: Sequence[ChatMessage]) -> str: ...


class CoverageReasoner(Protocol):
    def extract_policy(self, text: str) -> PolicyExtraction: ...

    def extract_claim(self, text: str) -> ClaimExtraction: ...

    def select_clauses(self, policy: Policy, claim: Claim) -> list[str]:
        """Return the ids of the policy clauses that belong to this claim, in policy order."""
        ...

    def judge(self, request: ReasonerInput) -> ReasonerOutput:
        """Decide in a second call, from the claim and only the selected clauses."""
        ...
