from decimal import Decimal
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from claim_validator.models import ClauseKind


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True)


class DescribedEnum(StrEnum):
    """A string enum whose members each say when the model should choose them."""

    description: str

    def __new__(cls, value: str, description: str = "") -> Self:
        member = str.__new__(cls, value)
        member._value_ = value
        member.description = description
        return member


class Decision(DescribedEnum):
    COVERED = (
        "COVERED",
        "A coverage clause covers what happened, no exclusion applies, and no condition the "
        "coverage depends on is unmet. A deductible may still apply.",
    )
    NOT_COVERED = (
        "NOT_COVERED",
        "An exclusion applies, or a condition the coverage depends on is not met, or no coverage "
        "clause covers what happened.",
    )
    PARTIAL = (
        "PARTIAL",
        "Part of the claimed loss is covered and part is excluded or limited, so the claimed "
        "items split. Name the excluded items or the limiting clause.",
    )
    UNCERTAIN = (
        "UNCERTAIN",
        "The stated facts and the policy wording leave the outcome open. Choose it when (a) the "
        "wording is ambiguous, or a clause has several qualifying parts that the facts match only "
        "in part, or (b) evidence needed to confirm or rule out an exclusion or condition is "
        "missing from the claim. Choose it for no other reason, and always explain it in notes. "
        "A check that could change the outcome makes the result uncertain; a routine "
        "double-check of a clear result does not.",
    )


class RestrictionVerdict(DescribedEnum):
    APPLIES = ("applies", "The facts trigger the clause.")
    MAY_APPLY = (
        "may_apply",
        "The clause might be triggered, but the facts are unclear, only partly match, or are "
        "disputed. Also use it when only the claimant statement could settle the matter, when "
        "some elements are met and others are not_met or unclear, and when the clause wording "
        "can reasonably be read in more than one way and the facts fit the restriction under "
        "one of those readings.",
    )
    DOES_NOT_APPLY = (
        "does_not_apply",
        "The clause does not restrict this claim. Also the answer for a coverage clause that "
        "grants cover and for an endorsement that adds cover.",
    )


class ConditionVerdict(DescribedEnum):
    SATISFIED = ("satisfied", "The facts show the condition was met.")
    NOT_SATISFIED = (
        "not_satisfied",
        "The claim admits or shows a breach. A condition that needs several things to be true is "
        "not_satisfied as soon as one of them is clearly shown not met.",
    )
    UNVERIFIED = (
        "unverified",
        "The claim is silent about a routine, general-duty condition that need not be proven for "
        "this loss.",
    )
    UNKNOWN = (
        "unknown",
        "The claim is silent about a condition that is central to the loss; say in notes which "
        "fact is missing.",
    )


class PolicyIdentification(Strict):
    insurer: str | None = None
    """The insurance company, copied exactly as written."""
    policy_type: str | None = None
    """The kind of policy, for example motor or home, copied exactly as written."""
    policy_number: str | None = None
    """The policy number, copied exactly as written."""
    coverage_type: str | None = None
    """The coverage type or level stated for the policy, copied exactly as written."""
    period: str | None = None
    """The insurance period (start and end dates), copied exactly as written."""


class PolicyholderDetails(Strict):
    name: str | None = None
    """The insured person or company, copied exactly as written."""
    date_of_birth: str | None = None
    """The insured person's date of birth, copied exactly as written."""
    address: str | None = None
    """The insured person's address, copied exactly as written."""


class InsuredRisk(Strict):
    description: str | None = None
    """The insured object, for example the vehicle and its year, copied exactly as written."""
    identifier: str | None = None
    """The identifier of the insured object, for example the licence plate, copied as written."""


class FinancialTerms(Strict):
    premium: str | None = None
    """The whole line or phrase that states the premium, with its label and amount."""
    deductible: str | None = None
    """The whole line or phrase that states the deductible, with its label and amount."""


class ExtractedClause(Strict):
    clause_id: str | None = Field(default=None, max_length=64)
    """The item's own label, copied exactly as written at the start of its text, including words
    such as Article or Section; null when it has no label."""
    text: str = Field(min_length=1)
    """The item's text, copied exactly from its label to the end of the item."""


class SpecialConditionEffect(DescribedEnum):
    LIMITS_COVERAGE = ("limits_coverage", "The condition limits what is covered.")
    WAIVES_DEDUCTIBLE = ("waives_deductible", "Meeting the condition waives the deductible.")
    MODIFIES_PAYMENT = ("modifies_payment", "The condition changes how much is paid.")
    OTHER = ("other", "Any other effect.")


class ReportingDeadline(Strict):
    """A fixed time limit, counted from the incident, as written in the condition."""

    amount: str = Field(min_length=1, max_length=40)
    """The number of the time limit exactly as the condition writes it, for example 30 or thirty."""
    unit: str = Field(min_length=1, max_length=40)
    """The unit of the time limit exactly as the condition writes it, for example days."""


class SpecialCondition(Strict):
    clause_id: str | None = Field(default=None, max_length=64)
    """The condition's own label, copied exactly as written at the start of its text; null when
    it has no label."""
    text: str = Field(min_length=1)
    """The condition's text, copied exactly from its label to the end of the condition."""
    effect: SpecialConditionEffect = SpecialConditionEffect.OTHER
    """What the condition changes."""
    deadline: ReportingDeadline | None = None
    """Fill only when the condition requires the claim to be reported within a fixed time after
    the incident; otherwise null."""


class PolicyExtraction(Strict):
    identification: PolicyIdentification = Field(default_factory=PolicyIdentification)
    """Who issued the policy, its number and its period."""
    policyholder: PolicyholderDetails = Field(default_factory=PolicyholderDetails)
    """The insured person's name, date of birth and address."""
    insured_risk: InsuredRisk = Field(default_factory=InsuredRisk)
    """The insured object and its identifier."""
    financial_terms: FinancialTerms = Field(default_factory=FinancialTerms)
    """The premium and the deductible."""
    coverage: str | None = None
    """The complete insuring agreement as one block, with every article, benefit and limit it
    contains, in document order. Never split it, summarise it or leave parts out."""
    exclusions: list[ExtractedClause] = Field(default_factory=list)
    """One item per exclusion."""
    special_conditions: list[SpecialCondition] = Field(default_factory=list)
    """One item per special condition that changes what is covered or paid, for example a
    deductible waiver."""
    extraction_notes: str | None = Field(default=None, max_length=500)
    """A short note about anything unusual or that could not be placed; null if none."""


class ExtractedItem(Strict):
    description: str
    """The damaged or lost item, copied exactly as written."""
    amount: str | None = None
    """The amount claimed for this item, copied exactly as written; null when none is stated."""


class ClaimIdentification(Strict):
    insurer_document: str | None = None
    """The insurer and document title line, copied exactly as written."""
    claim_number: str | None = None
    """The claim number, copied exactly as written."""
    policy_number: str | None = None
    """The policy number the claim refers to, copied exactly as written."""
    policy_holder: str | None = None
    """The policy holder or claimant named in the claim, copied exactly as written."""


class IncidentOverview(Strict):
    incident_date: str | None = None
    """The date the incident happened, copied exactly as written."""
    incident_type: str | None = None
    """The kind of incident, for example collision, theft or fire, as written."""
    reported_date: str | None = None
    """The date the claim was reported, when the claim states one, copied exactly as written."""


class DamageAssessment(Strict):
    estimated_damage: str | None = None
    """The total claimed or estimated amount, copied exactly as written."""
    items: list[ExtractedItem] = Field(default_factory=list)
    """One entry for each damaged or lost item."""
    third_party: str | None = None
    """Whether a third party was involved, as written."""
    police_report: str | None = None
    """What the claim says about a police report, as written."""
    alcohol_substances: str | None = None
    """What the claim says about alcohol or substances, as written."""


class ClaimExtraction(Strict):
    identification: ClaimIdentification = Field(default_factory=ClaimIdentification)
    """Claim and policy identifiers."""
    incident: IncidentOverview = Field(default_factory=IncidentOverview)
    """When and what happened."""
    narrative: str | None = None
    """The description of what happened, copied exactly, without the claimant's own argument."""
    damage: DamageAssessment = Field(default_factory=DamageAssessment)
    """The damage, the items and the third-party, police and alcohol details."""
    claimant_statement: str | None = None
    """A passage where the claimant argues in their own favour, copied exactly, including its
    heading; null when there is none."""


class InputClause(Strict):
    clause_id: str
    kind: ClauseKind
    effect: str | None = None
    text: str


class InputItem(Strict):
    index: int
    description: str


class ReasonerInput(Strict):
    claimant_statement: str | None = None
    claim_items: list[InputItem] = Field(default_factory=list)
    claimant: str | None = None
    incident_date_text: str | None = None
    incident_type: str | None = None
    narrative: str | None = None
    third_party: str | None = None
    police_report: str | None = None
    alcohol_substances: str | None = None
    clauses: list[InputClause]
    restriction_ids: list[str]
    condition_ids: list[str]
    code_condition_verdicts: dict[str, ConditionVerdict] = Field(default_factory=dict)
    context_mode: Literal["full"] = "full"


class ElementStatus(DescribedEnum):
    MET = ("met", "The facts show this circumstance is present.")
    NOT_MET = ("not_met", "The facts show this circumstance is absent.")
    UNCLEAR = ("unclear", "The facts do not settle it.")


class ElementCheck(Strict):
    element: str = Field(min_length=1, max_length=300)
    """One circumstance the restriction needs, for example the kind of event or the place. List
    only circumstances of what happened, not who the insured is or what was damaged."""
    status: ElementStatus
    """Judged from the claim facts alone."""


class RestrictionEntry(Strict):
    clause_id: str
    """The id of the restriction clause, copied exactly from restriction_ids."""
    verdict: RestrictionVerdict
    """Whether the clause restricts this claim."""
    elements: list[ElementCheck] = Field(default_factory=list)
    """For every restriction that is not a coverage clause: the separate circumstances its
    trigger needs. If some are met and others are not_met or unclear, the verdict is may_apply,
    never does_not_apply. Compare a claim figure with a policy threshold directly when both use
    the same measure; call units unclear only when the documents name different units."""


class ConditionTarget(DescribedEnum):
    COVERAGE = ("coverage", "Failing the condition would stop the claim being covered.")
    DEDUCTIBLE_WAIVER = (
        "deductible_waiver",
        "The condition only decides whether the deductible is waived. Use only when the clause "
        "text says so; a condition with the effect waives_deductible is always this.",
    )
    OTHER_BENEFIT = (
        "other_benefit",
        "The condition only decides another benefit. Use only when the clause text says so.",
    )
    UNKNOWN = ("unknown", "The policy does not make this clear.")


class ConditionEntry(Strict):
    clause_id: str
    """The id of the condition clause, copied exactly from condition_ids."""
    verdict: ConditionVerdict
    """Whether the condition was met, judged from the claim facts."""
    target: ConditionTarget | None = None
    """What failing the condition affects. Set it for every condition verdict."""


class Conflict(Strict):
    clause_ids: list[str]
    """The ids of the clauses that contradict each other."""
    precedence_clause_id: str | None = None
    """The id of the clause that wins, only when a clause states the precedence; otherwise null."""


class Evidence(Strict):
    clause_id: str
    """The id of the clause the quote comes from."""
    quote: str
    """Words copied exactly from that clause that support the decision."""


class ReasonerOutput(Strict):
    decision: Decision
    """The outcome, decided from the verdicts below."""
    coverage_clause_ids: list[str] = Field(default_factory=list)
    """The ids of the coverage clauses that cover what happened."""
    restriction_verdicts: list[RestrictionEntry] = Field(default_factory=list)
    """One verdict for every id in restriction_ids."""
    condition_verdicts: list[ConditionEntry] = Field(default_factory=list)
    """One verdict for every id in condition_ids that is not in code_condition_verdicts."""
    conflicts: list[Conflict] = Field(default_factory=list)
    """Clauses that contradict each other, with the clause that takes precedence, if any."""
    excluded_item_indexes: list[int] = Field(default_factory=list)
    """The indexes of the claim items that are excluded; empty when none."""
    limit_clause_id: str | None = None
    """The clause that states a limit applying to this claim; otherwise null."""
    deductible_clause_id: str | None = None
    """The clause that states the deductible."""
    proportion_clause_id: str | None = None
    """The clause that states a covered proportion applying to this claim; otherwise null."""
    evidence: list[Evidence] = Field(default_factory=list)
    """Quotes copied word for word from the clauses. Required for every decision except
    UNCERTAIN."""
    confidence: float = Field(ge=0.0, le=1.0)
    """0.85 or more for a clear result, 0.5 to 0.8 when some ambiguity remains, below 0.5 for
    UNCERTAIN."""
    notes: str = ""
    """Short and plain, in this order: coverage, restrictions, conditions and deductible, and the
    specific checks a human adjuster should make. Explain every ambiguity and disputed fact."""


class ClauseSelection(Strict):
    """The policy clauses the model found relevant to one claim."""

    clause_ids: list[str]
    """The ids of the clauses that belong to this claim, copied exactly from clause_ids, each at
    most once."""
    notes: str = ""
    """One short sentence on how the clauses were chosen, or an empty string."""


class CoverageRef(Strict):
    clause_id: str
    section: str = ""


class ExclusionRef(Strict):
    clause_id: str
    verdict: Literal["applies", "may_apply"]


class DecisionEvidence(Strict):
    source: Literal["clause", "policy_field", "claim_field"]
    clause_id: str | None = None
    field: str | None = None
    quote: str


ContextMode = Literal["full", "oversized", "not_used"]


class CoverageDecision(Strict):
    decision: Decision
    applicable_coverage: list[CoverageRef]
    applicable_exclusions: list[ExclusionRef]
    deductible: Decimal | None = None
    covered_amount: Decimal | None = None
    excluded_amount: Decimal | None = None
    payable_amount: Decimal | None = None
    evidence: list[DecisionEvidence]
    confidence: float = Field(ge=0.0, le=1.0)
    context_mode: ContextMode
    notes: str

    @model_validator(mode="after")
    def _check_invariants(self) -> Self:
        pays = self.decision in (Decision.COVERED, Decision.PARTIAL)
        if not pays and (self.deductible is not None or self.payable_amount is not None):
            raise ValueError("deductible and payable_amount need COVERED or PARTIAL")
        splits = (self.covered_amount, self.excluded_amount)
        if self.decision is not Decision.PARTIAL and any(v is not None for v in splits):
            raise ValueError("covered_amount and excluded_amount need PARTIAL")
        if self.decision is Decision.UNCERTAIN and not self.notes.strip():
            raise ValueError("UNCERTAIN decisions must explain themselves in notes")
        return self


class ErrorBody(Strict):
    code: Literal[
        "policy_not_found",
        "claim_not_found",
        "invalid_input",
        "unsupported_media_type",
        "payload_too_large",
        "model_unavailable",
    ]
    message: str
    details: dict[str, object] | None = None


class ErrorResponse(Strict):
    error: ErrorBody
