from enum import Enum

from claim_validator.models import Claim, Policy


class PeriodCheck(Enum):
    INSIDE = "inside"
    OUTSIDE = "outside"
    UNKNOWN = "unknown"


def check_period(policy: Policy, claim: Claim) -> PeriodCheck:
    if policy.period_start is None or policy.period_end is None or claim.incident_date is None:
        return PeriodCheck.UNKNOWN
    inside = policy.period_start <= claim.incident_date <= policy.period_end
    return PeriodCheck.INSIDE if inside else PeriodCheck.OUTSIDE
