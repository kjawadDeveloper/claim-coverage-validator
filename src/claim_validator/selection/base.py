from dataclasses import dataclass, field
from typing import Literal, Protocol

from claim_validator.models import Claim, Clause, Policy


@dataclass(frozen=True)
class SelectionResult:
    clauses: list[Clause]
    mode: Literal["full"]
    notes: list[str] = field(default_factory=list)


class ClauseSelector(Protocol):
    def select(self, policy: Policy, claim: Claim) -> SelectionResult: ...
