from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

MAX_POLICY_CHARS = 200_000
MAX_CLAIM_CHARS = 50_000
MAX_POLICY_NAME_CHARS = 200
CURRENT_EXTRACTION_VERSION = 1


class ExtractionStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


class SourceFormat(StrEnum):
    JSON = "json"
    PLAIN = "plain"
    MARKDOWN = "markdown"
    DOCX = "docx"
    PDF = "pdf"


class ClauseKind(StrEnum):
    COVERAGE = "coverage"
    EXCLUSION = "exclusion"
    CONDITION = "condition"
    ENDORSEMENT = "endorsement"
    LIMIT = "limit"
    DEDUCTIBLE = "deductible"
    DEFINITION = "definition"
    OTHER = "other"


class AmountSource(StrEnum):
    SUBMITTED = "submitted"
    LABELLED_FIELD = "labelled_field"
    EXTRACTED = "extracted"
    SINGLE_FIGURE = "single_figure"
    NOT_FOUND = "not_found"
    CONFLICTING_FIGURES = "conflicting_figures"
    UNPARSEABLE = "unparseable"


_ALWAYS_INCLUDED_KINDS = frozenset(
    {ClauseKind.EXCLUSION, ClauseKind.CONDITION, ClauseKind.ENDORSEMENT}
)


class Clause(BaseModel):
    # The computed must_include is serialized, so reading a stored clause back must ignore extras.
    model_config = ConfigDict(extra="ignore", use_attribute_docstrings=True)

    clause_id: str = Field(min_length=1)
    """The clause's own label, such as Article 5.1, or a generated id such as E1, S1, coverage or
    deductible."""
    label: str | None = None
    """A heading or label for the clause, if the policy gives one."""
    section: str = ""
    """The policy section the clause belongs to."""
    kind: ClauseKind
    """What the clause is: coverage, exclusion, condition, endorsement, limit, deductible,
    definition or other."""
    keyword_flag: bool = False
    """True when the text contains restriction wording such as 'unless' or 'does not apply'."""
    effect: str | None = None
    """For a special condition: what it changes, such as waives_deductible."""
    text: str = Field(min_length=1)
    """The clause text, copied exactly from the policy."""
    deadline_amount: int | None = None
    """The verified number of the reporting deadline, for a condition that has one."""
    deadline_unit: str | None = None
    """The verified unit of the reporting deadline: hour, day, week or month."""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def must_include(self) -> bool:
        return self.kind in _ALWAYS_INCLUDED_KINDS or self.keyword_flag


class ClaimItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0)
    description: str = Field(min_length=1)
    amount: Decimal | None = None


class _StoredDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    source_format: SourceFormat
    filename: str | None = None
    extraction_status: ExtractionStatus
    extraction_error: str | None = None
    dropped_fields: list[str] = Field(default_factory=list)
    created_at: datetime
    extracted_at: datetime | None = None

    @model_validator(mode="after")
    def _check_shared_rules(self) -> Self:
        if not self.text.strip():
            raise ValueError("text must not be blank")
        if self.extraction_error and self.extraction_status is not ExtractionStatus.FAILED:
            raise ValueError("extraction_error is only set when extraction failed")
        return self


class Policy(_StoredDocument):
    policy_id: str
    name: str | None = Field(default=None, max_length=MAX_POLICY_NAME_CHARS)
    text: str = Field(min_length=1, max_length=MAX_POLICY_CHARS)
    holder: str | None = None
    policy_number: str | None = None
    period_text: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    insurer: str | None = None
    policy_type: str | None = None
    coverage_type: str | None = None
    holder_date_of_birth: str | None = None
    holder_address: str | None = None
    risk_description: str | None = None
    risk_identifier: str | None = None
    premium_text: str | None = None
    deductible_text: str | None = None
    extraction_note: str | None = None
    clauses: list[Clause] = Field(default_factory=list)
    extraction_version: int | None = None

    @model_validator(mode="after")
    def _check_clauses(self) -> Self:
        if self.extraction_status is ExtractionStatus.READY and not self.clauses:
            raise ValueError("a ready policy needs at least one clause")
        ids = [clause.clause_id for clause in self.clauses]
        if len(ids) != len(set(ids)):
            raise ValueError("clause ids must be unique")
        return self

    @model_validator(mode="after")
    def _check_period(self) -> Self:
        if (self.period_start is None) != (self.period_end is None):
            raise ValueError("period_start and period_end are set together")
        if self.period_start and self.period_end and self.period_start > self.period_end:
            raise ValueError("period_start must not be after period_end")
        return self


class Claim(_StoredDocument):
    claim_id: str
    text: str = Field(min_length=1, max_length=MAX_CLAIM_CHARS)
    claimant: str | None = None
    insurer_document: str | None = None
    claim_number: str | None = None
    policy_number: str | None = None
    incident_type: str | None = None
    narrative: str | None = None
    third_party: str | None = None
    police_report: str | None = None
    alcohol_substances: str | None = None
    incident_date_text: str | None = None
    incident_date: date | None = None
    reported_date_text: str | None = None
    reported_date: date | None = None
    claimed_amount: Decimal | None = Field(default=None, gt=0)
    amount_source: AmountSource = AmountSource.NOT_FOUND
    items: list[ClaimItem] = Field(default_factory=list)
    claimant_statement: str | None = None

    @property
    def facts_text(self) -> str:
        """The claim text without the claimant's own argument, when one was found."""
        if not self.claimant_statement:
            return self.text
        remaining = self.text.replace(self.claimant_statement, "", 1).strip()
        return remaining or self.text
