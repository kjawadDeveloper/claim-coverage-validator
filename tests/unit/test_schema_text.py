import contextlib

from claim_validator.reasoning.schema_text import collect_classes, describe_schema
from claim_validator.schemas import (
    ClaimExtraction,
    ClauseSelection,
    Decision,
    PolicyExtraction,
    ReasonerOutput,
    Strict,
)
from tests.scripted_model import ScriptedModelClient
from tests.scripts import decision_reply
from tests.unit.test_dspy_reasoner import decision_request, make, text_of


def test_every_decision_value_is_listed_with_when_to_choose_it() -> None:
    text = describe_schema(ReasonerOutput)

    for decision in Decision:
        assert f"{decision.value}: {decision.description}" in text
    assert "ambiguous" in Decision.UNCERTAIN.description


def test_fields_show_their_type_their_meaning_and_whether_they_may_be_left_out() -> None:
    text = describe_schema(ReasonerOutput)

    assert "  decision: Decision\n" in text
    assert "  confidence: float\n" in text
    assert "  limit_clause_id?: str | null\n      The clause that states a limit" in text
    assert "  evidence?: list[Evidence]" in text


def test_nested_classes_and_enums_are_described_once_before_the_class_that_uses_them() -> None:
    text = describe_schema(ReasonerOutput)

    assert text.count("\nRestrictionVerdict: use exactly one") == 1
    assert text.index("RestrictionEntry:") < text.index("ReasonerOutput:\n")
    assert text.index("RestrictionVerdict: use exactly") < text.index("RestrictionEntry:")


def test_a_small_strict_class_is_described_from_its_attribute_docstrings() -> None:
    class Small(Strict):
        name: str
        """Who it is."""

    assert describe_schema(Small, "answer").endswith("Small:\n  name: str\n      Who it is.")
    assert describe_schema(ClauseSelection).startswith('The value of "result"')


def test_the_decision_prompt_carries_the_class_text_and_no_json_schema() -> None:
    client = ScriptedModelClient("decide", [decision_reply()])
    reasoner, _, _ = make(decide=client)
    with contextlib.suppress(Exception):
        reasoner.judge(decision_request())

    system = text_of(client.requests[0], "system")
    assert "ReasonerOutput:" in system and "NOT_COVERED: An exclusion applies" in system
    assert "$defs" not in system and "additionalProperties" not in system


def test_every_field_and_enum_value_the_model_answers_with_has_a_description() -> None:
    for answer in (PolicyExtraction, ClaimExtraction, ClauseSelection, ReasonerOutput):
        enums, models = collect_classes(answer)
        for model in models.values():
            for name, info in model.model_fields.items():
                assert info.description, f"{model.__name__}.{name} has no description"
        for enum_type in enums.values():
            for member in enum_type:
                assert member.description, f"{enum_type.__name__}.{member.name} has no description"
