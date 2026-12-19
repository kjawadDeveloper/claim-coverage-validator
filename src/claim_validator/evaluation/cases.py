import json
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from claim_validator.schemas import ContextMode, Decision


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExpectedOutcome(_Strict):
    decision: Decision
    coverage_clause_ids: list[str] = Field(default_factory=list)
    exclusion_ids: list[str] = Field(default_factory=list)
    inline_exception_ids: list[str] = Field(default_factory=list)
    context_mode: ContextMode = "full"


class ExpectedExtraction(_Strict):
    holder_text: str | None = None
    policy_number: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    claimant_text: str | None = None
    incident_date: str | None = None
    reported_date: str | None = None
    claimed_amount: str | None = None
    clause_kinds: dict[str, str] = Field(default_factory=dict)


class _RawCase(_Strict):
    id: str
    tags: list[str] = Field(default_factory=list)
    policy_file: str
    claim: str
    expected: ExpectedOutcome
    expected_extraction: ExpectedExtraction | None = None
    twin_of: str | None = None


@dataclass
class EvalCase:
    id: str
    policy_text: str
    claim: str
    expected: ExpectedOutcome
    tags: list[str] = field(default_factory=list)
    expected_extraction: ExpectedExtraction | None = None
    twin_of: str | None = None


def load_cases(cases_dir: Path, policies_dir: Path) -> list[EvalCase]:
    """Load labelled invented cases; the folder a case sits in is added to its tags."""
    if not cases_dir.is_dir():
        raise ValueError(f"cases directory not found: {cases_dir.resolve()}")
    cases: list[EvalCase] = []
    for path in sorted(cases_dir.rglob("*.json")):
        try:
            raw = _RawCase.model_validate(json.loads(path.read_text()))
        except (ValidationError, json.JSONDecodeError) as error:
            raise ValueError(f"{path}: {error}") from error
        policy_path = policies_dir / raw.policy_file
        if not policy_path.is_file():
            raise ValueError(f"{path}: policy file {raw.policy_file} not found in {policies_dir}")
        folder = path.parent.relative_to(cases_dir).parts
        tags = sorted({*raw.tags, *folder})
        cases.append(
            EvalCase(
                id=raw.id,
                policy_text=policy_path.read_text(),
                claim=raw.claim,
                expected=raw.expected,
                tags=tags,
                expected_extraction=raw.expected_extraction,
                twin_of=raw.twin_of,
            )
        )
    if not cases:
        raise ValueError(f"no case files (*.json) found in {cases_dir.resolve()}")
    ids = [case.id for case in cases]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError(f"duplicate case ids: {duplicates}")
    for case in cases:
        if case.twin_of is not None and case.twin_of not in ids:
            raise ValueError(f"case {case.id}: twin_of {case.twin_of} is missing")
    return cases
