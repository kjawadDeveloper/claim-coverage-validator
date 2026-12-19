from datetime import UTC, datetime

from claim_validator.models import Clause, ClauseKind, ExtractionStatus, Policy, SourceFormat
from claim_validator.schemas import Evidence
from claim_validator.verification.citations import field_evidence, verify_evidence

TEXT = "1.1 We cover fire and lightning.\n\n2.1 We do not cover flood."


def make_policy() -> Policy:
    return Policy(
        policy_id="pol_1",
        text=TEXT,
        source_format=SourceFormat.PLAIN,
        extraction_status=ExtractionStatus.READY,
        clauses=[
            Clause(
                clause_id="1.1",
                kind=ClauseKind.COVERAGE,
                text="1.1 We cover fire and lightning.",
            ),
            Clause(
                clause_id="2.1",
                kind=ClauseKind.EXCLUSION,
                text="2.1 We do not cover flood.",
            ),
        ],
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_a_quote_inside_its_clause_is_verified_with_the_original_text() -> None:
    result = verify_evidence([Evidence(clause_id="1.1", quote="We cover  fire")], make_policy())

    assert result.failures == []
    assert [(e.source, e.clause_id, e.quote) for e in result.verified] == [
        ("clause", "1.1", "We cover fire")
    ]


def test_a_quote_from_a_different_clause_is_rejected() -> None:
    result = verify_evidence(
        [Evidence(clause_id="1.1", quote="We do not cover flood")], make_policy()
    )

    assert result.verified == []
    assert len(result.failures) == 1


def test_unknown_clause_ids_and_altered_quotes_are_rejected() -> None:
    result = verify_evidence(
        [
            Evidence(clause_id="9.9", quote="We cover fire"),
            Evidence(clause_id="1.1", quote="We cover hail"),
            Evidence(clause_id="1.1", quote=""),
        ],
        make_policy(),
    )

    assert result.verified == []
    assert len(result.failures) == 3


def test_policy_and_claim_field_evidence_points_at_the_document_text() -> None:
    evidence = field_evidence("policy_field", "holder", "Maria  Alvarez", "Holder: Maria Alvarez")

    assert evidence is not None
    assert (evidence.source, evidence.field, evidence.clause_id, evidence.quote) == (
        "policy_field",
        "holder",
        None,
        "Maria Alvarez",
    )
    assert field_evidence("claim_field", "claimant", "Someone Else", "Holder: Maria") is None
