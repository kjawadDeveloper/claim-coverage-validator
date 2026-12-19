# Data Model: Sectioned Extraction and Select-then-Judge Validation

> **Superseded note**: The first data model described typed segments, non-clause segments,
> `ClauseReview`, `VerifiedClauseReview` and request-scoped review tools. Those were removed. This
> file describes the internal contracts that exist now. `POST /validate` is unchanged; see
> [contracts/validate.md](contracts/validate.md). Source documents remain unchanged.

## Policy extraction

### `PolicyExtraction` (model output)

- `identification`: `insurer`, `policy_type`, `policy_number`, `coverage_type`, `period`.
- `policyholder`: `name`, `date_of_birth`, `address`.
- `insured_risk`: `description`, `identifier`.
- `financial_terms`: `premium`, `deductible`.
- `coverage: str | None`: one verbatim block holding the insuring agreement.
- `exclusions: list[{clause_id: str | None (max 64), text}]`.
- `special_conditions: list[{clause_id: str | None (max 64), text, effect, deadline}]`, with `effect` one of
  `limits_coverage`, `waives_deductible`, `modifies_payment`, `other` (default `other`). `deadline` is
  `{amount, unit}` copied as written (for example `thirty` and `days`) or null; code checks both
  appear in the condition, parses them (digits or words up to ninety-nine; hour, day, week, month)
  and stores `deadline_amount` and `deadline_unit` on the clause. An unverifiable deadline is
  dropped and listed in `dropped_fields` as `deadline of <clause id>`.
- `extraction_notes: str | None` (max 500 characters).

All fields are strict; unknown fields are rejected. The model does not segment the whole policy.

### Verification (`verification/policy_sections.py`)

`check_policy_sections(text, extraction) -> SectionsResult {fields, clauses, dropped_fields, problems}`.

- Every value is located in the unchanged text, ignoring whitespace-only differences; the stored
  value is the policy's own slice.
- A header value not found is stored as nothing, and its name is added to `dropped_fields`.
- Coverage, exclusion or condition text not found is a problem. No coverage, exclusion or
  condition text at all is also a problem. Problems are fed back to the model; after the retry
  bound the extraction raises `ExtractionVerificationError("extraction failed: ...")` and the policy
  is `failed`, storing no unverified clauses.
- There is no coverage percentage, no non-clause category, no classification-uncertainty flag and
  no code splitting.

### `Policy` (stored)

- `holder`, `holder_date_of_birth`, `holder_address`, `policy_number`, `period_text`,
  `period_start`, `period_end` (dates parsed by code), `insurer`, `policy_type`, `coverage_type`,
  `risk_description`, `risk_identifier`, `premium_text`, `deductible_text`.
- `extraction_note`, `dropped_fields`, `clauses`, `extraction_status`, `extraction_error`.
- `extraction_version: int | None`: `CURRENT_EXTRACTION_VERSION = 1`. A READY policy without it is
  re-extracted from its unchanged text before use; stale clauses are never served if that fails.
  (Earlier names `segmentation_note`, `segmentation_version`, `non_clause_segments` are gone.)
- Text outside the fixed sections is not stored; the original `text` is unchanged.

### `Clause`

- `clause_id`, `label`, `section`, `kind` (`coverage`, `exclusion`, `condition`, `endorsement`,
  `limit`, `deductible`, `definition`, `other`), `keyword_flag`, `effect`, `text`,
  `deadline_amount` and `deadline_unit` (a verified reporting deadline, conditions only).
- Built from the sections: `coverage` (kind coverage, the whole block), `deductible` (kind
  deductible, from `financial_terms.deductible`), each exclusion (kind exclusion, own id such as
  `Article 5.1`, or `E1`..), each special condition (kind condition, own id or `S1`.., with
  `effect`). Duplicate ids are made unique.
- `must_include` (computed, serialized): true for exclusion, condition and endorsement kinds or when
  `keyword_flag` is set.

## Claim extraction

### `ClaimExtraction` (model output)

- `identification`: `insurer_document`, `claim_number`, `policy_number`, `policy_holder`.
- `incident`: `incident_date`, `incident_type`, `reported_date`.
- `narrative`.
- `damage`: `estimated_damage`, `items: list[{description, amount}]`, `third_party`,
  `police_report`, `alcohol_substances`.
- `claimant_statement`.

Values are verified verbatim or dropped. Code parses dates and money. The claimed amount is taken
in this order: submitted, labelled field, a single currency figure, with the model amount only to
fill a gap or flag a conflict; code-parsed "Item - ..." lines win over model items.

### `Claim` (stored)

`claimant`, `insurer_document`, `claim_number`, `policy_number`, `incident_type`, `narrative`,
`third_party`, `police_report`, `alcohol_substances`, `incident_date_text` / `incident_date`,
`reported_date_text` / `reported_date`, `claimed_amount`, `amount_source`, `items`,
`claimant_statement`. The claimant statement is unverified and never used as evidence
(`facts_text` leaves it out).

## Validation

### `ClauseSelection`

`{clause_ids: list[str], notes: str}`: the clauses the model found relevant. An unknown id is an
invalid answer (UNCERTAIN).

### `ReasonerInput` (judgment request)

The claim facts (text without the claimant statement, items, claimant, incident date text,
incident type, narrative, third party, police report, alcohol/substances), only the selected
clauses (`clause_id`, `kind`, `effect`, `text`), `restriction_ids` (must_include clauses that are
not conditions), `condition_ids`, and the code's own condition verdicts.

### `ReasonerOutput` (judgment answer)

`decision`, `coverage_clause_ids`, `restriction_verdicts` (clause id, verdict `applies` /
`may_apply` / `does_not_apply`, elements with status `met` / `not_met` / `unclear`),
`condition_verdicts` (clause id, verdict `satisfied` / `not_satisfied` / `unverified`, `target`
`coverage` / `deductible_waiver` / `other_benefit` / `unknown`), `conflicts`,
`excluded_item_indexes`, `limit_clause_id`, `deductible_clause_id`, `proportion_clause_id`,
`evidence` (clause id and quote), `confidence`, `notes`. It contains no money amounts.

### Code checks and rules

- Citations verbatim against the stored clause text; clause ids known; restriction and condition
  verdicts complete; element check applied; conflicts checked.
- UNCERTAIN is first-class (ambiguous wording, partly matching criteria, missing corroboration). A
  multi-part condition with one part clearly not met is `not_satisfied`.
- A condition with `effect = waives_deductible`, or a model target `deductible_waiver`, never gates
  coverage. The deductible comes from the model-named deductible clause, or else the policy's
  `deductible` clause. A satisfied waiver gives deductible 0 and payable = claimed; an unconfirmed
  waiver keeps the full deductible and adds "Deductible waiver condition(s) <ids> were not shown to
  be met, so the full deductible applies."
- PARTIAL needs excluded items, a limit clause with a single amount, or a covered proportion.
  Deductible and payable exist only for COVERED and PARTIAL. Code computes all money.

### State transitions

Load (404 first) -> ensure both documents extracted (a failed extraction gives UNCERTAIN) ->
code-only eligibility (holder, incident date inside period, mechanical deadlines; may decide
early) -> `select_clauses` -> `judge` -> code verification and money -> `CoverageDecision`. Invalid
output and exceeded context limits give UNCERTAIN; an unavailable provider gives 503.
