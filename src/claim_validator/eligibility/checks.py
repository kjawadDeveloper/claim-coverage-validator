from claim_validator.decision import eligibility_decision
from claim_validator.eligibility.holder import NameMatch, match_names
from claim_validator.eligibility.period import PeriodCheck, check_period
from claim_validator.models import Claim, Policy
from claim_validator.schemas import CoverageDecision, Decision, DecisionEvidence
from claim_validator.verification.citations import field_evidence

CLEAR_FAILURE_CONFIDENCE = 0.9
UNCLEAR_CONFIDENCE = 0.2


def _evidence(
    policy: Policy,
    claim: Claim,
    policy_field: tuple[str, str | None],
    claim_field: tuple[str, str | None],
) -> list[DecisionEvidence]:
    found = [
        field_evidence("policy_field", policy_field[0], policy_field[1] or "", policy.text),
        field_evidence("claim_field", claim_field[0], claim_field[1] or "", claim.text),
    ]
    return [item for item in found if item is not None]


def check_eligibility(policy: Policy, claim: Claim) -> CoverageDecision | None:
    """Code-only checks: clear failures are NOT_COVERED, unclear or unknown values UNCERTAIN."""
    holder = match_names(policy.holder, claim.claimant)
    period = check_period(policy, claim)
    failures: list[str] = []
    evidence: list[DecisionEvidence] = []
    if holder is NameMatch.MISMATCH:
        failures.append(
            f"The claimant '{claim.claimant}' does not match the policyholder '{policy.holder}'."
        )
        evidence += _evidence(
            policy, claim, ("holder", policy.holder), ("claimant", claim.claimant)
        )
    if period is PeriodCheck.OUTSIDE:
        failures.append(
            f"The incident date '{claim.incident_date_text}' is outside the policy period "
            f"'{policy.period_text}'."
        )
        evidence += _evidence(
            policy,
            claim,
            ("period", policy.period_text),
            ("incident_date", claim.incident_date_text),
        )
    if failures:
        return eligibility_decision(
            Decision.NOT_COVERED, " ".join(failures), CLEAR_FAILURE_CONFIDENCE, evidence
        )
    unclear: list[str] = []
    if holder is NameMatch.UNCLEAR:
        unclear.append(
            "The claimant could not be matched to the policyholder (the name is missing or "
            "only partly matches)."
        )
    if period is PeriodCheck.UNKNOWN:
        unclear.append("The incident date or the policy period could not be determined.")
    if unclear:
        return eligibility_decision(Decision.UNCERTAIN, " ".join(unclear), UNCLEAR_CONFIDENCE, [])
    return None
