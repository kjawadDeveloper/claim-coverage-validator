from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from claim_validator.models import AmountSource, Claim, ClauseKind, ExtractionStatus, Policy


class ClauseOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clause_id: str
    label: str | None = None
    section: str
    kind: ClauseKind
    text: str


class PolicyCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_id: str
    extraction_status: ExtractionStatus
    holder: str | None
    policy_number: str | None
    period_start: str | None
    period_end: str | None
    dropped_fields: list[str]
    clauses: list[ClauseOut]
    extraction_note: str | None = None
    extraction_error: str | None = None
    model_status: str | None = None

    @classmethod
    def from_policy(cls, policy: Policy) -> "PolicyCreated":
        return cls(
            policy_id=policy.policy_id,
            extraction_status=policy.extraction_status,
            holder=policy.holder,
            policy_number=policy.policy_number,
            period_start=policy.period_start.isoformat() if policy.period_start else None,
            period_end=policy.period_end.isoformat() if policy.period_end else None,
            dropped_fields=policy.dropped_fields,
            clauses=[
                ClauseOut(
                    clause_id=c.clause_id,
                    label=c.label,
                    section=c.section,
                    kind=c.kind,
                    text=c.text,
                )
                for c in policy.clauses
            ],
            extraction_note=policy.extraction_note,
            extraction_error=policy.extraction_error,
            model_status=(
                "model_unavailable"
                if policy.extraction_status is ExtractionStatus.PENDING
                else None
            ),
        )


class ClaimCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    extraction_status: ExtractionStatus
    claimant: str | None
    incident_date: str | None
    claimed_amount: Decimal | None
    amount_source: AmountSource
    dropped_fields: list[str]
    model_status: str | None = None

    @classmethod
    def from_claim(cls, claim: Claim) -> "ClaimCreated":
        return cls(
            claim_id=claim.claim_id,
            extraction_status=claim.extraction_status,
            claimant=claim.claimant,
            incident_date=claim.incident_date.isoformat() if claim.incident_date else None,
            claimed_amount=claim.claimed_amount,
            amount_source=claim.amount_source,
            dropped_fields=claim.dropped_fields,
            model_status=(
                "model_unavailable" if claim.extraction_status is ExtractionStatus.PENDING else None
            ),
        )


class ValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    policy_id: str
