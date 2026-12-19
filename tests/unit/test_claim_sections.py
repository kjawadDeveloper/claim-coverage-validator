from datetime import UTC, date, datetime
from decimal import Decimal

from claim_validator.ingestion.extraction import apply_claim_extraction
from claim_validator.models import AmountSource, ClaimItem, ExtractionStatus
from claim_validator.schemas import (
    ClaimExtraction,
    ClaimIdentification,
    DamageAssessment,
    ExtractedItem,
    IncidentOverview,
)
from tests.factories import ready_claim

NOW = datetime(2026, 2, 2, tzinfo=UTC)

TEXT = (
    "Invented Insurance - Claim Form\n"
    "Claim number: CL-77\n"
    "Policy number: HP-2026-0042\n"
    "Claimant: Maria Alvarez\n"
    "Date of Incident: 10 March 2026\n"
    "Date Reported: 12 March 2026\n"
    "Estimated Damage: $4,200.00\n\n"
    "Description: A pipe burst in the kitchen and flooded the floor.\n"
    "Police report: filed on 11 March 2026.\n"
    "Third party: none involved.\n"
    "Alcohol: none.\n"
    '"The pipe burst while I was asleep," said the claimant.\n'
)


def pending_claim(text: str = TEXT, **kwargs):  # type: ignore[no-untyped-def]
    claim = ready_claim(text, claimant=None, incident=None, reported=None, **kwargs)
    return claim.model_copy(update={"extraction_status": ExtractionStatus.PENDING})


def full_extraction() -> ClaimExtraction:
    return ClaimExtraction(
        identification=ClaimIdentification(
            insurer_document="Invented  Insurance - Claim Form",
            claim_number="CL-77",
            policy_number="HP-2026-0042",
            policy_holder="Maria Alvarez",
        ),
        incident=IncidentOverview(
            incident_date="10 March 2026",
            incident_type="pipe burst",
            reported_date="12 March 2026",
        ),
        narrative="A pipe burst in the kitchen and flooded the floor.",
        damage=DamageAssessment(
            estimated_damage="$4,200.00",
            third_party="none involved",
            police_report="filed on 11 March 2026",
            alcohol_substances="Alcohol: none",
        ),
        claimant_statement="The pipe burst while I was asleep",
    )


def test_new_fields_are_stored_as_the_claims_own_text() -> None:
    claim = apply_claim_extraction(pending_claim(), full_extraction(), NOW)

    assert claim.extraction_status is ExtractionStatus.READY and claim.extracted_at == NOW
    assert claim.insurer_document == "Invented Insurance - Claim Form"
    assert claim.claim_number == "CL-77"
    assert claim.policy_number == "HP-2026-0042"
    assert claim.claimant == "Maria Alvarez"
    assert claim.narrative == "A pipe burst in the kitchen and flooded the floor."
    assert claim.third_party == "none involved"
    assert claim.police_report == "filed on 11 March 2026"
    assert claim.alcohol_substances == "Alcohol: none"
    assert claim.claimant_statement == "The pipe burst while I was asleep"
    assert (claim.incident_date, claim.reported_date) == (date(2026, 3, 10), date(2026, 3, 12))
    assert claim.dropped_fields == []


def test_values_that_are_not_in_the_text_are_dropped_and_listed() -> None:
    extraction = ClaimExtraction(
        identification=ClaimIdentification(claim_number="ZZ-1", policy_number="HP-2026-0042"),
        incident=IncidentOverview(incident_type="meteor strike"),
        narrative="Aliens did it.",
        damage=DamageAssessment(police_report="no report", third_party="a unicorn"),
    )

    claim = apply_claim_extraction(pending_claim(), extraction, NOW)

    assert claim.policy_number == "HP-2026-0042"
    assert claim.claim_number is None and claim.incident_type is None
    assert claim.narrative is None and claim.police_report is None and claim.third_party is None
    assert claim.dropped_fields == [
        "claim_number",
        "incident_type",
        "narrative",
        "third_party",
        "police_report",
    ]


def test_a_labelled_amount_still_wins_over_an_extracted_one() -> None:
    claim = pending_claim()
    claim = claim.model_copy(
        update={"claimed_amount": Decimal("4200.00"), "amount_source": AmountSource.LABELLED_FIELD}
    )
    extraction = ClaimExtraction(damage=DamageAssessment(estimated_damage="$4,200.00"))

    done = apply_claim_extraction(claim, extraction, NOW)

    assert (done.claimed_amount, done.amount_source) == (
        Decimal("4200.00"),
        AmountSource.LABELLED_FIELD,
    )


def test_an_extracted_amount_fills_a_missing_one() -> None:
    text = "Roof repair cost $2,000."
    claim = pending_claim(text, amount=None)
    claim = claim.model_copy(update={"amount_source": AmountSource.NOT_FOUND})

    done = apply_claim_extraction(
        claim, ClaimExtraction(damage=DamageAssessment(estimated_damage="$2,000")), NOW
    )

    assert (done.claimed_amount, done.amount_source) == (Decimal("2000"), AmountSource.EXTRACTED)


def test_an_invented_amount_is_dropped() -> None:
    claim = pending_claim("Roof repair.", amount=None)
    claim = claim.model_copy(update={"amount_source": AmountSource.NOT_FOUND})

    done = apply_claim_extraction(
        claim, ClaimExtraction(damage=DamageAssessment(estimated_damage="$2,000")), NOW
    )

    assert done.claimed_amount is None
    assert done.dropped_fields == ["amount"]


def test_extracted_items_are_used_only_when_code_found_none() -> None:
    text = "Claimant: A B\nOur sofa: $500 was ruined."
    extraction = ClaimExtraction(
        damage=DamageAssessment(
            items=[
                ExtractedItem(description="sofa", amount="$500"),
                ExtractedItem(description="piano"),
            ]
        )
    )

    claim = apply_claim_extraction(pending_claim(text, amount=None), extraction, NOW)

    assert [(i.index, i.description, i.amount) for i in claim.items] == [
        (0, "sofa", Decimal("500"))
    ]
    assert "items" in claim.dropped_fields


def test_code_found_items_win_over_extracted_ones() -> None:
    text = "Claimant: A B\nOur sofa: $500 was ruined."
    code_items = [ClaimItem(index=0, description="Our sofa", amount=Decimal("500"))]
    extraction = ClaimExtraction(
        damage=DamageAssessment(items=[ExtractedItem(description="sofa", amount="$500")])
    )

    claim = apply_claim_extraction(pending_claim(text, items=code_items), extraction, NOW)

    assert claim.items == code_items
    assert "items" not in claim.dropped_fields
