from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from claim_validator.models import (
    Claim,
    ClaimItem,
    Clause,
    ClauseKind,
    ExtractionStatus,
    Policy,
    SourceFormat,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def make_clause(**overrides: object) -> Clause:
    values: dict[str, object] = {
        "clause_id": "2.1",
        "section": "Exclusions",
        "kind": ClauseKind.OTHER,
        "keyword_flag": False,
        "text": "Flood damage is not covered.",
    }
    values.update(overrides)
    return Clause.model_validate(values)


def make_policy(**overrides: object) -> Policy:
    values: dict[str, object] = {
        "policy_id": "pol_1",
        "text": "Flood damage is not covered.",
        "source_format": SourceFormat.PLAIN,
        "extraction_status": ExtractionStatus.PENDING,
        "clauses": [make_clause()],
        "created_at": NOW,
    }
    values.update(overrides)
    return Policy.model_validate(values)


def make_claim(**overrides: object) -> Claim:
    values: dict[str, object] = {
        "claim_id": "clm_1",
        "text": "A pipe burst.",
        "source_format": SourceFormat.PLAIN,
        "extraction_status": ExtractionStatus.PENDING,
        "created_at": NOW,
    }
    values.update(overrides)
    return Claim.model_validate(values)


def test_clause_kind_is_the_one_the_model_assigned() -> None:
    assert make_clause(kind=ClauseKind.EXCLUSION).kind is ClauseKind.EXCLUSION


def test_a_ready_policy_needs_clauses_but_a_pending_one_may_have_none() -> None:
    assert make_policy(extraction_status=ExtractionStatus.PENDING, clauses=[]).clauses == []
    with pytest.raises(ValidationError):
        make_policy(extraction_status=ExtractionStatus.READY, clauses=[])


def test_policy_rejects_duplicate_clause_ids() -> None:
    with pytest.raises(ValidationError):
        make_policy(clauses=[make_clause(), make_clause(text="Another.")])


@pytest.mark.parametrize(
    ("kind", "keyword_flag", "expected"),
    [
        (ClauseKind.EXCLUSION, False, True),
        (ClauseKind.CONDITION, False, True),
        (ClauseKind.ENDORSEMENT, False, True),
        (ClauseKind.COVERAGE, True, True),
        (ClauseKind.COVERAGE, False, False),
        (ClauseKind.LIMIT, False, False),
    ],
)
def test_must_include_is_kind_or_keyword_scan(
    kind: ClauseKind, keyword_flag: bool, expected: bool
) -> None:
    clause = make_clause(kind=kind, keyword_flag=keyword_flag)

    assert clause.must_include is expected


def test_policy_rejects_blank_text() -> None:
    with pytest.raises(ValidationError):
        make_policy(text="")


def test_policy_name_is_limited_to_200_characters() -> None:
    assert make_policy(name="n" * 200).name == "n" * 200
    with pytest.raises(ValidationError):
        make_policy(name="n" * 201)


def test_a_ready_policy_needs_at_least_one_clause() -> None:
    with pytest.raises(ValidationError):
        make_policy(extraction_status=ExtractionStatus.READY, clauses=[])


def test_policy_period_needs_both_dates_in_order() -> None:
    with pytest.raises(ValidationError):
        make_policy(period_start=date(2026, 1, 1))
    with pytest.raises(ValidationError):
        make_policy(period_start=date(2026, 12, 31), period_end=date(2026, 1, 1))
    ok = make_policy(period_start=date(2026, 1, 1), period_end=date(2026, 12, 31))
    assert ok.period_end == date(2026, 12, 31)


def test_policy_error_only_makes_sense_when_failed() -> None:
    with pytest.raises(ValidationError):
        make_policy(extraction_error="boom")
    failed = make_policy(extraction_status=ExtractionStatus.FAILED, extraction_error="boom")
    assert failed.extraction_error == "boom"


def test_claim_text_is_limited_to_50000_characters() -> None:
    with pytest.raises(ValidationError):
        make_claim(text="x" * 50_001)


def test_claim_amount_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        make_claim(claimed_amount=Decimal("0"))
    assert make_claim(claimed_amount=Decimal("10.50")).claimed_amount == Decimal("10.50")


def test_claim_item_indexes_start_at_zero() -> None:
    with pytest.raises(ValidationError):
        ClaimItem(index=-1, description="sofa", amount=None)
