from claim_validator.models import ClauseKind
from claim_validator.schemas import (
    ExtractedClause,
    FinancialTerms,
    PolicyExtraction,
    PolicyholderDetails,
    PolicyIdentification,
    SpecialCondition,
)
from claim_validator.verification.policy_sections import check_policy_sections

TEXT = (
    "Invented Mutual\n"
    "Policy number: HP-1\n"
    "Holder: Maria Alvarez\n\n"
    "1.1 We cover fire and theft.\n\n"
    "2.1 We exclude flood damage.\n"
    "2.2 We exclude war.\n\n"
    "3.1 The deductible is waived for fire.\n"
    "Deductible: $500\n"
)


def clause(result, clause_id):  # type: ignore[no-untyped-def]
    return next(c for c in result.clauses if c.clause_id == clause_id)


def test_values_are_stored_as_the_policys_own_slice() -> None:
    extraction = PolicyExtraction(
        identification=PolicyIdentification(insurer="Invented  Mutual", policy_number="HP-1"),
        policyholder=PolicyholderDetails(name="Maria Alvarez"),
        coverage="1.1 We  cover fire\nand theft.",
    )

    result = check_policy_sections(TEXT, extraction)

    assert result.problems == [] and result.dropped_fields == []
    assert result.fields["insurer"] == "Invented Mutual"
    assert result.fields["policy_number"] == "HP-1"
    assert result.fields["holder"] == "Maria Alvarez"
    assert result.fields["period"] is None
    assert clause(result, "coverage").text == "1.1 We cover fire and theft."
    assert clause(result, "coverage").kind is ClauseKind.COVERAGE
    assert all(c.text in TEXT for c in result.clauses)


def test_header_values_not_in_the_text_are_dropped_and_listed() -> None:
    extraction = PolicyExtraction(
        identification=PolicyIdentification(policy_number="X-9", period="forever"),
        policyholder=PolicyholderDetails(name="Someone Else"),
        coverage="1.1 We cover fire and theft.",
    )

    result = check_policy_sections(TEXT, extraction)

    assert result.dropped_fields == ["policy_number", "period", "holder"]
    assert result.fields["policy_number"] is None and result.fields["holder"] is None
    assert result.problems == []


def test_unverifiable_exclusion_text_is_a_problem() -> None:
    extraction = PolicyExtraction(
        coverage="1.1 We cover fire and theft.",
        exclusions=[
            ExtractedClause(clause_id="2.1", text="2.1 We exclude flood damage."),
            ExtractedClause(clause_id="9.9", text="Something nobody wrote."),
        ],
    )

    result = check_policy_sections(TEXT, extraction)

    assert len(result.problems) == 1
    assert "exclusion" in result.problems[0] and "9.9" in result.problems[0]
    assert [c.clause_id for c in result.clauses] == ["coverage", "2.1"]


def test_unverifiable_coverage_text_is_a_problem() -> None:
    result = check_policy_sections(TEXT, PolicyExtraction(coverage="We cover everything."))

    assert len(result.problems) == 1 and result.problems[0].startswith("coverage")
    assert result.clauses == []


def test_an_empty_extraction_produces_a_problem() -> None:
    result = check_policy_sections(TEXT, PolicyExtraction())

    assert result.clauses == []
    assert len(result.problems) == 1
    assert "no coverage, exclusion or special condition text" in result.problems[0]


def test_header_values_alone_do_not_make_a_usable_extraction() -> None:
    extraction = PolicyExtraction(policyholder=PolicyholderDetails(name="Maria Alvarez"))

    result = check_policy_sections(TEXT, extraction)

    assert result.fields["holder"] == "Maria Alvarez"
    assert result.problems


def test_missing_ids_are_generated_in_order() -> None:
    extraction = PolicyExtraction(
        exclusions=[
            ExtractedClause(text="2.1 We exclude flood damage."),
            ExtractedClause(text="2.2 We exclude war."),
        ],
        special_conditions=[SpecialCondition(text="3.1 The deductible is waived for fire.")],
    )

    result = check_policy_sections(TEXT, extraction)

    assert [(c.clause_id, c.kind) for c in result.clauses] == [
        ("E1", ClauseKind.EXCLUSION),
        ("E2", ClauseKind.EXCLUSION),
        ("S1", ClauseKind.CONDITION),
    ]


def test_clause_ids_are_unique_even_when_the_model_repeats_one() -> None:
    extraction = PolicyExtraction(
        exclusions=[
            ExtractedClause(clause_id="2.1", text="2.1 We exclude flood damage."),
            ExtractedClause(clause_id="2.1", text="2.2 We exclude war."),
            ExtractedClause(clause_id="coverage", text="2.2 We exclude war."),
        ],
        coverage="1.1 We cover fire and theft.",
    )

    result = check_policy_sections(TEXT, extraction)

    ids = [c.clause_id for c in result.clauses]
    assert len(ids) == len(set(ids)) == 4
    assert ids[0] == "coverage" and "2.1" in ids and "2.1-2" in ids and "coverage-2" in ids


def test_the_special_condition_effect_is_carried_to_the_clause() -> None:
    extraction = PolicyExtraction(
        exclusions=[ExtractedClause(text="2.1 We exclude flood damage.")],
        special_conditions=[
            SpecialCondition(
                clause_id="3.1",
                text="3.1 The deductible is waived for fire.",
                effect="waives_deductible",
            )
        ],
    )

    result = check_policy_sections(TEXT, extraction)

    assert clause(result, "3.1").effect == "waives_deductible"
    assert clause(result, "E1").effect is None


def test_a_deductible_clause_is_created_from_the_financial_terms() -> None:
    extraction = PolicyExtraction(
        financial_terms=FinancialTerms(deductible="Deductible: $500"),
        coverage="1.1 We cover fire and theft.",
    )

    result = check_policy_sections(TEXT, extraction)

    deductible = clause(result, "deductible")
    assert deductible.kind is ClauseKind.DEDUCTIBLE
    assert deductible.text == "Deductible: $500"
    assert result.fields["deductible"] == "Deductible: $500"


def test_an_unverifiable_deductible_is_dropped_and_creates_no_clause() -> None:
    extraction = PolicyExtraction(
        financial_terms=FinancialTerms(deductible="Deductible: $9,999"),
        coverage="1.1 We cover fire and theft.",
    )

    result = check_policy_sections(TEXT, extraction)

    assert result.dropped_fields == ["deductible"]
    assert [c.clause_id for c in result.clauses] == ["coverage"]


def test_the_keyword_flag_is_set_from_the_clause_text() -> None:
    text = "We cover fire unless the building is vacant."
    result = check_policy_sections(text, PolicyExtraction(coverage=text))

    assert clause(result, "coverage").keyword_flag is True


DEADLINE_TEXT = (
    "1.1 We cover fire.\n\n"
    "4.1 The claim must be reported to us within thirty (30) days of the date of loss.\n"
)


def deadline_extraction(amount: str, unit: str) -> PolicyExtraction:
    return PolicyExtraction(
        coverage="1.1 We cover fire.",
        special_conditions=[
            SpecialCondition(
                clause_id="4.1",
                text=(
                    "4.1 The claim must be reported to us within thirty (30) days of the date "
                    "of loss."
                ),
                deadline={"amount": amount, "unit": unit},  # type: ignore[arg-type]
            )
        ],
    )


def test_a_stated_deadline_written_in_words_is_stored_as_a_number_and_unit() -> None:
    result = check_policy_sections(DEADLINE_TEXT, deadline_extraction("thirty", "days"))

    stored = clause(result, "4.1")
    assert (stored.deadline_amount, stored.deadline_unit) == (30, "day")
    assert result.dropped_fields == []


def test_a_deadline_that_is_not_written_in_the_condition_is_dropped_and_listed() -> None:
    result = check_policy_sections(DEADLINE_TEXT, deadline_extraction("45", "days"))

    stored = clause(result, "4.1")
    assert stored.deadline_amount is None and stored.deadline_unit is None
    assert result.dropped_fields == ["deadline of 4.1"]


def test_a_deadline_with_an_unknown_unit_is_dropped_and_listed() -> None:
    text = DEADLINE_TEXT.replace("days", "fortnights")
    extraction = deadline_extraction("thirty", "fortnights")
    extraction.special_conditions[0].text = extraction.special_conditions[0].text.replace(
        "days", "fortnights"
    )

    result = check_policy_sections(text, extraction)

    assert clause(result, "4.1").deadline_amount is None
    assert result.dropped_fields == ["deadline of 4.1"]
