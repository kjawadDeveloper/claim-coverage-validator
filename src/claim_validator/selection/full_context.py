from claim_validator.models import Claim, Policy
from claim_validator.selection.base import SelectionResult


class AllClausesSelector:
    """Returns every clause; retrieval can replace this behind ClauseSelector."""

    def select(self, policy: Policy, claim: Claim) -> SelectionResult:
        return SelectionResult(clauses=list(policy.clauses), mode="full")
