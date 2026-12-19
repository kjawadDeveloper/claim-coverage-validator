from datetime import UTC, date, datetime
from decimal import Decimal

from claim_validator.models import (
    CURRENT_EXTRACTION_VERSION,
    AmountSource,
    Claim,
    ClaimItem,
    Clause,
    ExtractionStatus,
    Policy,
    SourceFormat,
)
from claim_validator.reasoning.base import CoverageReasoner
from claim_validator.schemas import ReasonerInput, ReasonerOutput
from tests.conftest import fixture_text
from tests.scripted_policy import scripted_clauses

NOW = datetime(2026, 1, 1, tzinfo=UTC)
RESTRICTION_IDS = ["1.1", "2.1", "2.2", "2.3", "5.1"]
CONDITION_IDS = ["3.1", "3.2"]


def ready_policy(
    text: str | None = None,
    *,
    holder: str | None = "Maria Alvarez",
    period: tuple[date, date] | None = (date(2026, 1, 1), date(2026, 12, 31)),
    policy_id: str = "pol_1",
) -> Policy:
    body = fixture_text("policy_homeowner.md") if text is None else text
    clauses: list[Clause] = scripted_clauses(body)
    return Policy(
        policy_id=policy_id,
        text=body,
        source_format=SourceFormat.MARKDOWN,
        extraction_status=ExtractionStatus.READY,
        holder=holder,
        policy_number="HP-2026-0042",
        period_text="1 January 2026 to 31 December 2026" if period else None,
        period_start=period[0] if period else None,
        period_end=period[1] if period else None,
        clauses=clauses,
        extraction_version=CURRENT_EXTRACTION_VERSION,
        created_at=NOW,
    )


def ready_claim(
    text: str | None = None,
    *,
    amount: Decimal | None = Decimal("4200.00"),
    claimant: str | None = "Maria Alvarez",
    incident: date | None = date(2026, 3, 10),
    reported: date | None = date(2026, 3, 12),
    items: list[ClaimItem] | None = None,
    claim_id: str = "clm_1",
) -> Claim:
    return Claim(
        claim_id=claim_id,
        text=fixture_text("claim_covered.txt") if text is None else text,
        source_format=SourceFormat.PLAIN,
        extraction_status=ExtractionStatus.READY,
        claimant=claimant,
        incident_date=incident,
        reported_date=reported,
        claimed_amount=amount,
        amount_source=AmountSource.LABELLED_FIELD if amount else AmountSource.NOT_FOUND,
        items=items or [],
        created_at=NOW,
    )


def covered_output(**overrides: object) -> ReasonerOutput:
    values: dict[str, object] = {
        "decision": "COVERED",
        "coverage_clause_ids": ["1.1"],
        "restriction_verdicts": [
            {"clause_id": clause_id, "verdict": "does_not_apply"} for clause_id in RESTRICTION_IDS
        ],
        "condition_verdicts": [
            {"clause_id": clause_id, "verdict": "satisfied"} for clause_id in CONDITION_IDS
        ],
        "deductible_clause_id": "4.2",
        "evidence": [
            {
                "clause_id": "1.1",
                "quote": "sudden and accidental discharge of water from a plumbing system",
            }
        ],
        "confidence": 0.9,
        "notes": "Burst pipe is a named peril.",
    }
    values.update(overrides)
    return ReasonerOutput.model_validate(values)


def judge(reasoner: CoverageReasoner, request: ReasonerInput) -> ReasonerOutput:
    """Run only the judgment stage."""
    return reasoner.judge(request)
