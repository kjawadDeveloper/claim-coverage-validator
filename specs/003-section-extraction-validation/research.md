# Research: Sectioned Extraction and Select-then-Judge Validation

> **Superseded note**: The first research notes covered a ReAct clause-review agent with
> per-clause review records, tool budgets and whole-policy segmentation. All of that was removed.
> This file records the decisions behind what is built.

## R1. Fixed sections instead of whole-policy segmentation

**Decision**: The extraction model copies the key parts of a policy into fixed sections:
identification, policyholder, insured_risk, financial_terms, one verbatim `coverage` block,
`exclusions` and `special_conditions` (each with its own id; conditions with an `effect`), and
`extraction_notes`. Code locates every value in the unchanged text, ignoring whitespace only, and
stores the policy's own slice. Unverifiable header values are dropped and listed in
`dropped_fields`. Unverifiable coverage, exclusion or condition text, or none at all, is a problem
the model is asked to fix; if it still fails, extraction is `failed` (`extraction failed:`,
`ExtractionVerificationError`). Text outside the sections (definitions, claims procedure) is not stored.

**Rationale**: Asking the model to cover the whole policy needed a coverage threshold and a
non-clause category, and a clause cut short could still pass. Copying a small set of sections and
checking each one is simpler to verify and keeps every stored value traceable to the document.

**Alternatives considered**: Whole-policy segmentation with a 70% check and keyword gap scan (a
short omitted clause could pass). Exhaustive character accounting with non-clause segments and a
classification-uncertainty flag (more machinery, still no proof of meaning). Deterministic code
splitting (violates constitution III).

**Limit**: Verification proves a value is in the document, not that it is the right section. A
liability limit inside the coverage block is not separately applied.

## R2. Sections become clauses

**Decision**: `coverage` (kind coverage, the whole block), `deductible` (kind deductible, from
`financial_terms.deductible`), exclusions (kind exclusion) and special conditions (kind condition,
with `Clause.effect`). Ids are the policy's own (`Article 5.1`) or `E1`.. / `S1`..; duplicates are
made unique. `Clause.must_include` is true for exclusion, condition and endorsement kinds or
keyword-flagged text.

**Rationale**: Validation needs a stable clause list; the restriction kinds must always reach the
judgment.

## R3. Stale extractions

**Decision**: `Policy.extraction_version` records the extraction format (`CURRENT_EXTRACTION_VERSION
= 1`). A READY policy without it is re-extracted from its unchanged text before use; a failed
re-extraction never serves stale clauses. The fields `segmentation_note`, `segmentation_version`
and `non_clause_segments` were renamed to `extraction_note` and `extraction_version` or removed.
`claim-reset` counts rows in SQL so data in an old format can still be counted and removed.

**Alternatives considered**: Trust old READY records (unsafe); bulk-delete (destructive).

## R4. Select-then-judge

**Decision**: After code-only eligibility (holder match, incident date inside the period,
mechanical deadlines), `select_clauses` is one decision-client call returning `ClauseSelection
{clause_ids, notes}`; an unknown id is an invalid answer. `judge` is one decision call
(`DECIDE_INSTRUCTIONS`) over only the selected clauses and the claim facts (incident type, third
party, police report, alcohol/substances, narrative). The model returns a `ReasonerOutput`
(decision, coverage clause ids, restriction verdicts with elements, condition verdicts with a
target, conflicts, excluded item indexes, limit/deductible/proportion clause ids, evidence quotes,
confidence, notes). Code verifies citations, ids, verdict completeness, the element check and
conflicts, and computes money.

**Rationale**: Narrowing the policy to relevant clauses keeps the judgment focused; every other
safeguard stays in code. Two model calls are easy to bound and to script in tests.

**Alternatives considered**: A ReAct clause-review agent with read-only tools and per-clause review
records (removed: heavy, hard to bound, no better decisions); one call over the whole policy
(no selection step).

## R5. UNCERTAIN, waiver and money

**Decision**: UNCERTAIN is first-class: ambiguous wording, partly matching qualifying criteria and
missing corroborating evidence. A multi-part condition with one part clearly not met is
`not_satisfied`. A condition marked `waives_deductible`, or given target `deductible_waiver`,
never gates coverage. The deductible comes from the clause the model names or, if none, the
policy's `deductible` clause. A satisfied waiver sets deductible 0 and payable = claimed; an
unconfirmed waiver keeps the deductible and adds the waiver note. PARTIAL needs excluded items, a
limit clause with a single amount, or a covered proportion. Deductible and payable exist only for
COVERED and PARTIAL. The model never states or computes money.

**Rationale**: Treating a benefit condition as a coverage condition wrongly denies claims; letting
the model compute money breaks the deterministic invariants.

## R6. Claim extraction

**Decision**: Fixed claim sections with verbatim-or-dropped values; dates and money parsed by
code. Claimed amount order: submitted, labelled field, single currency figure, model amount only to
fill a gap or flag a conflict; code-parsed "Item - ..." lines win. The claimant statement is never
evidence.

## R7. Tests, evaluation and costs

**Decision**: The default suite (566 tests) uses scripted clients, HTTP/SQLite and invented data.
`tests/anthropic/test_real_flow.py` holds opt-in real tests for the sample motor policy with
`claim_track_day.txt` (UNCERTAIN, Article 5.2), `claim_dui_barrier.txt` (NOT_COVERED, Article 5.3)
and `claim_rear_end.txt` (COVERED, waiver, deductible 0). `evals/car/` holds a separate eval set
(4 cases) run with `claim-eval --cases evals/car/cases --policies evals/car/policies`. Constitution
5.0.0 (now 6.2.0) allows a clearly labelled real-sample set outside the invented default set (principles VI
and VII). Paid hosted evaluations stay manual, warned, and gated by a typed `yes`; AI coding
agents never start them.

**Alternatives considered**: Mixing real samples into the default set (blurs the invented-data
rule); ungated hosted evaluation (unexpected charges).
