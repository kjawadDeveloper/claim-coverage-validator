from claim_validator.verification.schema import check_clause_references
from tests.factories import covered_output, ready_policy


def test_known_clause_ids_pass() -> None:
    output = covered_output(
        restriction_verdicts=[{"clause_id": "2.1", "verdict": "does_not_apply"}],
        limit_clause_id="4.1",
    )

    assert check_clause_references(output, ready_policy()) == []


def test_every_clause_reference_in_the_output_must_exist_in_the_policy() -> None:
    output = covered_output(
        coverage_clause_ids=["9.9"],
        restriction_verdicts=[{"clause_id": "8.8", "verdict": "applies"}],
        condition_verdicts=[{"clause_id": "7.7", "verdict": "satisfied"}],
        conflicts=[{"clause_ids": ["6.6", "1.1"], "precedence_clause_id": "5.5"}],
        limit_clause_id="4.4",
        deductible_clause_id="3.3",
        proportion_clause_id="2.9",
        evidence=[{"clause_id": "1.9", "quote": "x"}],
    )

    problems = check_clause_references(output, ready_policy())

    unknown = {"9.9", "8.8", "7.7", "6.6", "5.5", "4.4", "3.3", "2.9", "1.9"}
    assert all(any(u in p for p in problems) for u in unknown)
    assert len(problems) == len(unknown)
