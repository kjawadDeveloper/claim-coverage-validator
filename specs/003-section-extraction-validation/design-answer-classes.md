# Design: Answer Classes Describe Their Own Schema

**Feature**: 003-section-extraction-validation | **Status**: Implemented

## Problem

The model must answer with structured data (`PolicyExtraction`, `ClaimExtraction`,
`ClauseSelection`, `ReasonerOutput`). The meaning of each field, and of each allowed value, used
to live in three places that drifted apart:

- the prompt text (for example "UNCERTAIN: the wording is ambiguous or evidence is missing"),
- the class that validates the answer (field names and types only), and
- the JSON schema DSPy added to the prompt, which had no meanings and was long (escaped `$defs`,
  `title`, `anyOf`, `$ref`).

A rule changed in one place and not in the others. The model saw the rule twice in different
words, or not at all.

## Decision

**The answer classes are the single source of the schema's meaning.** The class that validates
the answer also tells the model what each field and each value means. The prompt is generated
from the classes, and the instructions keep only the procedure.

## Rules

1. **Field meaning is an attribute docstring.** Answer classes extend `Strict`, which sets
   `use_attribute_docstrings=True`. The string under a field is its description:

   ```python
   confidence: float = Field(ge=0.0, le=1.0)
   """0.85 or more for a clear result, below 0.5 for UNCERTAIN."""
   ```

   No `Field(description=...)` wrappers: the class stays readable and the text sits next to the
   field it explains.
2. **Enum values say when to choose them.** Every enum the model answers with extends
   `DescribedEnum`; each member is `(value, description)`. This holds for `Decision`,
   `RestrictionVerdict`, `ConditionVerdict`, `ElementStatus`, `ConditionTarget` and
   `SpecialConditionEffect`. A closed set of options is an enum, not a `Literal`, so that each
   option can carry its own description.
3. **Copy, do not summarise.** The description of a field the model copies from a document says
   so ("copied exactly as written"). Code still verifies every copied value.
4. **The model never states money.** No field asks for an amount; fields name clauses and item
   indexes, and code computes the figures.
5. **Meaning moves, behaviour does not.** When a rule is moved out of the prompt into a
   description, its wording is kept. Verification, retries and strict validation are unchanged.

## How the prompt is built

- `reasoning/schema_text.py: describe_schema(model, field_name)` walks the class and renders:
  - every enum once, with one line per value and its description,
  - every class once, leaves first, with `name: type` and the description under each field,
  - `?` after a field name that may be left out, and `| null` for nullable types.
- `_ClassAdapter` (a `dspy.JSONAdapter` subclass in `reasoning/dspy_reasoner.py`) puts that text
  in the system prompt in place of DSPy's JSON schema. The model still answers with one JSON
  object (`{"result": {...}}`), and DSPy still parses and validates it against the class.
- Instructions (`reasoning/prompts.py`) keep the role, the data rules, the principles, the steps
  and the decision order. They no longer repeat what a decision, a verdict or a field means.

Example of the generated text:

```text
Decision: use exactly one of these values.
  COVERED: A coverage clause covers what happened, no exclusion applies, ...
  UNCERTAIN: The stated facts and the policy wording leave the outcome open. Choose it when ...

ReasonerOutput:
  decision: Decision
      The outcome, decided from the verdicts below.
  limit_clause_id?: str | null
      The clause that states a limit applying to this claim; otherwise null.
```

## Changing the schema

- **Add a field:** add it to the class with an attribute docstring. The prompt and the validation
  both pick it up. A test fails if the field has no description in the rendered text.
- **Add an enum value:** add a member with its description. Do not describe the value in the
  prompt instructions.
- **Change a rule about a value:** edit the member's description, not the instructions.

## Consequences

- **Smaller, clearer prompt:** the decision system prompt fell from about 15,300 to about 11,100
  characters because the JSON schema and the repeated meanings are gone.
- **One place to review:** a reviewer reads the class to see what the model is told.
- **Risk:** the model gets plain text, not a formal JSON schema, so a weaker model may follow the
  format a little less strictly. Invalid answers are still rejected and retried, and the car
  evaluation (`evals/car/`) is the check that decisions did not change.
- **Not done yet:** the extraction instructions still repeat some of what the field descriptions
  say; trim them after the evaluation shows the decision results.

## Alternatives rejected

- **`Field(description=...)` on every field:** works with DSPy's JSON schema, but clutters the
  classes and keeps the long schema in the prompt.
- **Meaning only in the prompt instructions:** the status quo; it drifts from the classes.
- **A hand-written prompt copy of the schema:** a second source that can go stale.

## Tests

`tests/unit/test_schema_text.py`: every decision value appears with its description; fields show
type, meaning and the optional marker; nested classes and enums are listed once and in order; a
small `Strict` class renders from its docstrings; the decision prompt contains the class text and
no JSON-schema keywords.
