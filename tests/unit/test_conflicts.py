from claim_validator.verification.citations import verify_evidence
from claim_validator.verification.conflicts import unresolved_conflicts
from tests.factories import covered_output, ready_policy

ENDORSEMENT = {"clause_id": "5.1", "quote": "Coverage for water that backs up"}


def check(**overrides: object) -> list[str]:
    output = covered_output(**overrides)
    citations = verify_evidence(output.evidence, ready_policy())
    return unresolved_conflicts(output, citations)


def test_no_conflicts_means_nothing_unresolved() -> None:
    assert check() == []


def test_a_conflict_without_precedence_is_unresolved() -> None:
    problems = check(conflicts=[{"clause_ids": ["5.1", "1.1"], "precedence_clause_id": None}])

    assert len(problems) == 1
    assert "5.1" in problems[0] and "precedence" in problems[0]


def test_precedence_counts_only_when_a_verified_quote_states_it() -> None:
    conflict = [{"clause_ids": ["5.1", "1.1"], "precedence_clause_id": "5.1"}]
    stated = [
        {"clause_id": "1.1", "quote": "We cover direct physical loss"},
        ENDORSEMENT,
    ]

    assert check(conflicts=conflict, evidence=stated) == []
    assert len(check(conflicts=conflict)) == 1  # no evidence for the precedence clause
    bogus = [{"clause_id": "5.1", "quote": "this was never written"}]
    assert len(check(conflicts=conflict, evidence=bogus)) == 1
