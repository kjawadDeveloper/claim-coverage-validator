from datetime import datetime
from decimal import Decimal

from claim_validator.ingestion.claim_amount import (
    AmountResult,
    parse_money,
    reconcile_extracted_amount,
)
from claim_validator.ingestion.normalize import parse_date, parse_period
from claim_validator.models import (
    CURRENT_EXTRACTION_VERSION,
    Claim,
    ClaimItem,
    ExtractionStatus,
    Policy,
)
from claim_validator.reasoning.base import ExtractionVerificationError
from claim_validator.schemas import ClaimExtraction, ExtractedItem, PolicyExtraction
from claim_validator.verification.policy_sections import check_policy_sections
from claim_validator.verification.quotes import locate_verbatim


class _Verified:
    """Keeps values that appear in the text (stored as the text's own slice) and lists the rest."""

    def __init__(self, text: str) -> None:
        self._text = text
        self.dropped: list[str] = []

    def keep(self, name: str, value: str | None) -> str | None:
        if not value or not value.strip():
            return None
        found = locate_verbatim(self._text, value)
        if found is None:
            self.dropped.append(name)
        return found


def apply_policy_extraction(policy: Policy, extraction: PolicyExtraction, now: datetime) -> Policy:
    """Store the model's sections once they are verified against the unchanged text.

    Sections that cannot be verified raise ExtractionVerificationError; nothing is stored from them.
    """
    sections = check_policy_sections(policy.text, extraction)
    if sections.problems:
        raise ExtractionVerificationError("extraction failed: " + "; ".join(sections.problems))
    fields = sections.fields
    period_text = fields["period"]
    period = parse_period(period_text) if period_text else None
    note = (extraction.extraction_notes or "").strip() or None
    return policy.model_copy(
        update={
            "extraction_status": ExtractionStatus.READY,
            "extraction_error": None,
            "extracted_at": now,
            "insurer": fields["insurer"],
            "policy_type": fields["policy_type"],
            "policy_number": fields["policy_number"],
            "coverage_type": fields["coverage_type"],
            "period_text": period_text,
            "period_start": period[0] if period else None,
            "period_end": period[1] if period else None,
            "holder": fields["holder"],
            "holder_date_of_birth": fields["holder_date_of_birth"],
            "holder_address": fields["holder_address"],
            "risk_description": fields["risk_description"],
            "risk_identifier": fields["risk_identifier"],
            "premium_text": fields["premium"],
            "deductible_text": fields["deductible"],
            "dropped_fields": sections.dropped_fields,
            "extraction_note": note,
            "clauses": sections.clauses,
            "extraction_version": CURRENT_EXTRACTION_VERSION,
        }
    )


def apply_claim_extraction(claim: Claim, extraction: ClaimExtraction, now: datetime) -> Claim:
    verified = _Verified(claim.text)
    ident = extraction.identification
    incident = extraction.incident
    damage = extraction.damage
    claimant = verified.keep("claimant", ident.policy_holder)
    incident_text = verified.keep("incident_date", incident.incident_date)
    reported_text = verified.keep("reported_date", incident.reported_date)
    amount_text = verified.keep("amount", damage.estimated_damage)
    amount = reconcile_extracted_amount(
        AmountResult(claim.claimed_amount, claim.amount_source), amount_text
    )
    statement = verified.keep("claimant_statement", extraction.claimant_statement)
    items = claim.items or _verified_items(claim.text, damage.items, verified)
    return claim.model_copy(
        update={
            "extraction_status": ExtractionStatus.READY,
            "extraction_error": None,
            "extracted_at": now,
            "claimant": claimant,
            "insurer_document": verified.keep("insurer_document", ident.insurer_document),
            "claim_number": verified.keep("claim_number", ident.claim_number),
            "policy_number": verified.keep("policy_number", ident.policy_number),
            "incident_type": verified.keep("incident_type", incident.incident_type),
            "narrative": verified.keep("narrative", extraction.narrative),
            "third_party": verified.keep("third_party", damage.third_party),
            "police_report": verified.keep("police_report", damage.police_report),
            "alcohol_substances": verified.keep("alcohol_substances", damage.alcohol_substances),
            "incident_date_text": incident_text,
            "incident_date": parse_date(incident_text) if incident_text else None,
            "reported_date_text": reported_text,
            "reported_date": parse_date(reported_text) if reported_text else None,
            "claimed_amount": amount.amount,
            "amount_source": amount.source,
            "items": items,
            "claimant_statement": statement,
            "dropped_fields": verified.dropped,
        }
    )


def _verified_items(
    text: str, extracted: list[ExtractedItem], verified: _Verified
) -> list[ClaimItem]:
    """Code-parsed itemized lines win; otherwise keep only model items found in the text."""
    items: list[ClaimItem] = []
    item_dropped = False
    for entry in extracted:
        description = locate_verbatim(text, entry.description)
        if description is None:
            item_dropped = True
            continue
        amount: Decimal | None = None
        if entry.amount:
            amount_text = locate_verbatim(text, entry.amount)
            amount = parse_money(amount_text) if amount_text else None
        items.append(ClaimItem(index=len(items), description=description, amount=amount))
    if item_dropped:
        verified.dropped.append("items")
    return items
