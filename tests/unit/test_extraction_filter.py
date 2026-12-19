from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from claim_validator.ingestion.extraction import apply_claim_extraction, apply_policy_extraction
from claim_validator.models import (
    CURRENT_EXTRACTION_VERSION,
    AmountSource,
    ClauseKind,
    ExtractionStatus,
)
from claim_validator.reasoning.base import ExtractionVerificationError
from claim_validator.schemas import (
    ClaimExtraction,
    ClaimIdentification,
    DamageAssessment,
    IncidentOverview,
    PolicyExtraction,
    PolicyholderDetails,
    PolicyIdentification,
)
from tests.conftest import fixture_text
from tests.factories import ready_claim, ready_policy
from tests.scripted_policy import scripted_extraction

NOW = datetime(2026, 2, 2, tzinfo=UTC)


def pending_policy(text: str | None = None):  # type: ignore[no-untyped-def]
    body = fixture_text("policy_homeowner.md") if text is None else text
    return ready_policy(body, holder=None, period=None).model_copy(
        update={
            "extraction_status": ExtractionStatus.PENDING,
            "policy_number": None,
            "period_text": None,
            "clauses": [],
            "extraction_version": None,
        }
    )


def extraction_for(
    text: str | None = None,
    holder: str | None = None,
    policy_number: str | None = None,
    period: str | None = None,
) -> PolicyExtraction:
    """What a model would return for the invented policy, with the given header fields."""
    body = fixture_text("policy_homeowner.md") if text is None else text
    return scripted_extraction(body).model_copy(
        update={
            "policyholder": PolicyholderDetails(name=holder),
            "identification": PolicyIdentification(policy_number=policy_number, period=period),
        }
    )


def pending_claim(text: str | None = None, **kwargs):  # type: ignore[no-untyped-def]
    claim = ready_claim(text, claimant=None, incident=None, reported=None, **kwargs)
    return claim.model_copy(update={"extraction_status": ExtractionStatus.PENDING})


def test_verbatim_policy_values_are_kept_and_the_period_is_normalized_by_code() -> None:
    extraction = extraction_for(
        holder="Maria Alvarez",
        policy_number="HP-2026-0042",
        period="1 January 2026 to 31 December 2026",
    )

    policy = apply_policy_extraction(pending_policy(), extraction, NOW)

    assert policy.extraction_status is ExtractionStatus.READY
    assert policy.extracted_at == NOW
    assert policy.holder == "Maria Alvarez"
    assert policy.policy_number == "HP-2026-0042"
    assert (policy.period_start, policy.period_end) == (date(2026, 1, 1), date(2026, 12, 31))
    assert policy.dropped_fields == []


def test_whitespace_differences_store_the_documents_own_text() -> None:
    policy = apply_policy_extraction(
        pending_policy(), extraction_for(holder="Maria   Alvarez"), NOW
    )

    assert policy.holder == "Maria Alvarez"


def test_values_that_are_not_in_the_text_are_dropped_and_listed() -> None:
    extraction = extraction_for(holder="Someone Else", policy_number="X-1", period="forever")

    policy = apply_policy_extraction(pending_policy(), extraction, NOW)

    assert (policy.holder, policy.policy_number, policy.period_text) == (None, None, None)
    assert policy.dropped_fields == ["policy_number", "period", "holder"]
    assert policy.extraction_status is ExtractionStatus.READY


def test_a_period_that_cannot_be_read_keeps_the_text_but_no_dates() -> None:
    text = fixture_text("policy_homeowner.md").replace(
        "1 January 2026 to 31 December 2026", "the 2026 calendar year"
    )

    done = apply_policy_extraction(
        pending_policy(text), extraction_for(text, period="the 2026 calendar year"), NOW
    )

    assert done.period_text == "the 2026 calendar year"
    assert done.period_start is None and done.period_end is None


def test_clauses_are_stored_with_their_section_kinds_and_the_policys_own_text() -> None:
    policy = apply_policy_extraction(pending_policy(), extraction_for(), NOW)

    kinds = {c.clause_id: c.kind for c in policy.clauses}
    assert kinds == {
        "coverage": ClauseKind.COVERAGE,
        "deductible": ClauseKind.DEDUCTIBLE,
        "2.1": ClauseKind.EXCLUSION,
        "2.2": ClauseKind.EXCLUSION,
        "2.3": ClauseKind.EXCLUSION,
        "3.1": ClauseKind.CONDITION,
        "3.2": ClauseKind.CONDITION,
    }
    assert all(c.text in policy.text for c in policy.clauses)
    assert policy.extraction_version == CURRENT_EXTRACTION_VERSION


def test_sections_that_are_not_in_the_policy_fail_explicitly_and_store_nothing() -> None:
    invented = PolicyExtraction(coverage="A clause nobody wrote.")

    with pytest.raises(ExtractionVerificationError, match="extraction failed"):
        apply_policy_extraction(pending_policy(), invented, NOW)


def test_an_empty_extraction_fails_explicitly() -> None:
    with pytest.raises(
        ExtractionVerificationError, match="no coverage, exclusion or special condition"
    ):
        apply_policy_extraction(pending_policy(), PolicyExtraction(), NOW)


def test_claim_values_are_verified_and_dates_normalized_in_code() -> None:
    extraction = ClaimExtraction(
        identification=ClaimIdentification(policy_holder="Maria Alvarez"),
        incident=IncidentOverview(incident_date="10 March 2026", reported_date="12 March 2026"),
    )

    claim = apply_claim_extraction(pending_claim(), extraction, NOW)

    assert claim.claimant == "Maria Alvarez"
    assert claim.incident_date_text == "10 March 2026"
    assert claim.incident_date == date(2026, 3, 10)
    assert claim.reported_date == date(2026, 3, 12)
    assert claim.extraction_status is ExtractionStatus.READY


def test_invented_claim_values_are_dropped() -> None:
    extraction = ClaimExtraction(
        identification=ClaimIdentification(policy_holder="John Smith"),
        incident=IncidentOverview(incident_date="1 January 1999"),
    )

    claim = apply_claim_extraction(pending_claim(), extraction, NOW)

    assert claim.claimant is None and claim.incident_date is None
    assert claim.dropped_fields == ["claimant", "incident_date"]


def test_a_verified_extracted_amount_fills_a_missing_claimed_amount() -> None:
    claim = pending_claim(
        "Claimant: A B\nThe repair costs $2,000 for the roof and $50 for tiles.", amount=None
    )
    claim = claim.model_copy(update={"amount_source": AmountSource.CONFLICTING_FIGURES})

    unchanged = apply_claim_extraction(
        claim, ClaimExtraction(damage=DamageAssessment(estimated_damage="$2,000")), NOW
    )

    assert unchanged.claimed_amount is None  # conflicting figures stay conflicting

    open_claim = pending_claim("Roof repair, two thousand dollars.", amount=None)
    open_claim = open_claim.model_copy(update={"amount_source": AmountSource.NOT_FOUND})
    text_claim = open_claim.model_copy(update={"text": "Roof repair cost $2,000."})

    filled = apply_claim_extraction(
        text_claim, ClaimExtraction(damage=DamageAssessment(estimated_damage="$2,000")), NOW
    )

    assert (filled.claimed_amount, filled.amount_source) == (
        Decimal("2000"),
        AmountSource.EXTRACTED,
    )


def test_model_items_are_used_only_when_code_found_no_itemized_lines() -> None:
    text = "Claimant: A B\nOur sofa: $500 was ruined."
    extraction = ClaimExtraction.model_validate(
        {"damage": {"items": [{"description": "sofa", "amount": "$500"}, {"description": "piano"}]}}
    )

    claim = apply_claim_extraction(pending_claim(text, amount=None), extraction, NOW)

    assert [(i.index, i.description, i.amount) for i in claim.items] == [
        (0, "sofa", Decimal("500"))
    ]
    assert "items" in claim.dropped_fields
