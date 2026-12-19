from claim_validator.models import Claim, Policy
from claim_validator.schemas import (
    ClaimExtraction,
    PolicyExtraction,
    ReasonerInput,
    ReasonerOutput,
)


class FakeReasoner:
    """A CoverageReasoner double for unit tests of code that sits above the reasoner."""

    def __init__(
        self,
        policy: PolicyExtraction | Exception | None = None,
        claim: ClaimExtraction | Exception | None = None,
        decision: ReasonerOutput | Exception | None = None,
    ) -> None:
        self.policy = policy or PolicyExtraction()
        self.claim = claim or ClaimExtraction()
        self.decision = decision
        self.policy_calls = 0
        self.claim_calls = 0
        self.decision_requests: list[ReasonerInput] = []

    def extract_policy(self, text: str) -> PolicyExtraction:
        self.policy_calls += 1
        if isinstance(self.policy, Exception):
            raise self.policy
        return self.policy

    def extract_claim(self, text: str) -> ClaimExtraction:
        self.claim_calls += 1
        if isinstance(self.claim, Exception):
            raise self.claim
        return self.claim

    def select_clauses(self, policy: Policy, claim: Claim) -> list[str]:
        return [c.clause_id for c in policy.clauses]

    def judge(self, request: ReasonerInput) -> ReasonerOutput:
        self.decision_requests.append(request)
        if self.decision is None:
            raise AssertionError("no decision scripted")
        if isinstance(self.decision, Exception):
            raise self.decision
        return self.decision
