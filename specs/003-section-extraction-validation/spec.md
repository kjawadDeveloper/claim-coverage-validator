# Feature Specification: Sectioned Extraction and Select-then-Judge Validation

**Feature Branch**: `main` (existing branch; no feature branch created)

**Created**: 2026-12-18

**Status**: Implemented (rewritten 2026-12-19; see the superseded note below)

**Input**: Extract policies and claims into fixed, code-verified sections instead of segmenting the whole policy; validate a claim by letting the model select the relevant clauses and then judge only those; treat UNCERTAIN as a first-class outcome; keep a deductible waiver separate from coverage eligibility; preserve the `POST /validate` contract; test with scripted models and evaluate with a clearly labelled real-sample set, without unapproved paid calls.

> **Superseded note**: This feature was first written for a bounded read-only clause-review
> agent (per-clause review records, then a separate judgment). That agent was removed. The
> feature now consists of (a) fixed-section policy and claim extraction and (b) a select-then-judge
> validation: one clause-selection call, then one judgment call over only the selected clauses.
> The requirement ids FR-001–FR-019 and SC-001–SC-010 are kept; removed items are marked
> "Removed".

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Extract a policy and a claim into fixed sections (Priority: P1)

An adjuster submits a policy and a claim. The model copies the key parts into fixed sections. For a policy these are identification, policyholder, insured risk, financial terms, the coverage block, the exclusions and the special conditions. For a claim they are identification, incident, narrative, damage and the claimant's statement. Code checks every copied value against the unchanged text. A value that is not in the text is dropped or sent back for a fix; it is never stored.

**Why this priority**: A decision is only as reliable as the clauses and facts it starts from. Asking the model to segment a whole policy let a clause be cut short or left out unnoticed. Copying fixed sections and verifying each one keeps what is stored traceable to the document.

**Independent Test**: Submit an invented policy and claim with scripted extraction replies. Verify that every stored value is the document's own slice, that an unverifiable header value is dropped and listed in `dropped_fields`, and that unverifiable coverage, exclusion or condition text is retried and then fails extraction explicitly.

**Acceptance Scenarios**:

1. **Given** a policy with an insuring agreement, exclusions with their own numbering and special conditions, **When** it is extracted, **Then** the coverage block becomes one clause with id `coverage`, each exclusion and special condition becomes a clause under its own id (for example `Article 5.1`, or `E1` / `S1` when it has none), and the financial terms' deductible becomes a clause with id `deductible`.
2. **Given** a value the model returns that differs from the document only in whitespace, **When** it is verified, **Then** it is accepted and the stored value is the document's own text.
3. **Given** a header value (insurer, holder, policy number, period, risk, premium, deductible) that is not found in the document, **When** it is verified, **Then** it is dropped, listed in `dropped_fields`, and the extraction otherwise continues.
4. **Given** coverage, exclusion or condition text that is not found in the document, or no such text at all, **When** it is verified, **Then** the model is asked to correct it within the bounded retry limit; if it still fails, extraction is `failed` with an `extraction failed:` error and no unverified clauses are stored.
5. **Given** a claim, **When** it is extracted, **Then** its dates and amounts are parsed by code, the claimant's statement is kept but never used as evidence, and the claimed amount follows the documented order (submitted, labelled field, single currency figure, with the model's amount only to fill a gap or flag a conflict).
6. **Given** policy text outside the fixed sections (definitions, claims procedure), **When** the policy is extracted, **Then** that text is not stored as clauses; the original text stays stored unchanged.
7. **Given** a stored READY policy without the current `extraction_version`, **When** it is validated, **Then** it is re-extracted from its unchanged text before use.

---

### User Story 2 - Validate with UNCERTAIN as a first-class result (Priority: P1)

An adjuster validates an existing policy and claim. After code-only eligibility checks, the model selects the clauses that bear on the claim, then judges the claim over only those clauses and the claim facts. Code verifies the result and computes all money. When the wording is ambiguous, the qualifying criteria are only partly matched, or corroborating evidence is missing, the answer is UNCERTAIN rather than a guess.

**Why this priority**: A wrong confident answer is worse than a handed-off one, and a policy only becomes decidable once the relevant clauses are in front of the model.

**Independent Test**: Validate invented policy and claim pairs over real HTTP/SQLite with scripted model clients; check the two model calls, the clause ids that reach the judgment, and each decision class.

**Acceptance Scenarios**:

1. **Given** a policy and claim that pass eligibility, **When** validation runs, **Then** one call selects clause ids (unknown ids make the answer invalid) and one call judges over only the selected clauses plus the claim facts (incident type, third party, police report, alcohol/substances, narrative).
2. **Given** a model decision, **When** code verifies it, **Then** citations are verbatim, clause ids are known, restriction and condition verdicts are complete, element checks and conflicts are applied, and the monetary amounts are computed in code, never stated by the model.
3. **Given** ambiguous wording, partly matching qualifying criteria or missing corroborating evidence, **When** the model judges, **Then** UNCERTAIN is an accepted result and is returned with notes as HTTP 200.
4. **Given** a multi-part condition where one part is clearly not met, **When** it is judged, **Then** the condition is `not_satisfied`.
5. **Given** a model answer that cannot be verified, an invalid selection, an exceeded context limit or a failed extraction, **When** validation completes, **Then** the response is UNCERTAIN with an explanation; an unavailable provider stays HTTP 503.
6. **Given** an unknown claim or policy id, **When** validation is requested, **Then** the existing 404 is returned before any model call.
7. **Given** a PARTIAL answer, **When** code checks it, **Then** it requires excluded items, a limit clause with a single amount, or a covered proportion; otherwise it is downgraded.

---

### User Story 3 - A deductible waiver does not gate coverage (Priority: P1)

An adjuster validates a claim under a policy that waives the deductible when a separate condition is met (for example the other driver admits fault). A waiver condition that is not met affects the deductible, not coverage itself.

**Why this priority**: Treating a benefit condition as a coverage condition wrongly denies an otherwise covered claim.

**Independent Test**: Validate an invented claim against an invented policy with a waiver using scripted verdicts for a met, unmet and unclear waiver condition.

**Acceptance Scenarios**:

1. **Given** a condition marked `waives_deductible` (or given the target `deductible_waiver` by the model), **When** it is not satisfied, **Then** it does not gate coverage and the full deductible applies.
2. **Given** a satisfied waiver condition, **When** the decision is built, **Then** the deductible is 0 and the payable amount equals the claimed amount.
3. **Given** a waiver condition not shown to be met, **When** the decision is built, **Then** the notes say "Deductible waiver condition(s) <ids> were not shown to be met, so the full deductible applies."
4. **Given** a deductible, **When** it is computed, **Then** it comes from the deductible clause the model names or, if none, from the policy's `deductible` clause; deductible and payable amounts exist only for COVERED and PARTIAL.
5. **Given** a distinct, clearly failed coverage condition or an applicable exclusion, **When** validated, **Then** it is still enforced under the ordinary rules.

---

### User Story 4 - Evaluate on a real-sample set and keep tests offline (Priority: P2)

A developer runs the default tests with scripted model clients and no key or server. An operator can evaluate a real model on a separate, clearly labelled real-sample set (the sample motor policy with three claims) without mixing it into the invented default set.

**Why this priority**: Scripted tests prove application behaviour only; real documents show how a real model behaves, but they must not blur the invented-data rule or incur unexpected charges.

**Independent Test**: Run the default suite with provider keys unset; run `claim-eval --cases evals/car/cases --policies evals/car/policies` only on a human's request.

**Acceptance Scenarios**:

1. **Given** the default configuration, **When** tests run, **Then** they use scripted clients and no model server, API key or paid call.
2. **Given** the opt-in real-API tests in `tests/anthropic/test_real_flow.py`, **When** the operator enables them, **Then** the sample motor policy with `claim_track_day.txt` gives UNCERTAIN (Article 5.2), `claim_dui_barrier.txt` gives NOT_COVERED (Article 5.3) and `claim_rear_end.txt` gives COVERED with deductible 0 (waiver).
3. **Given** `evals/car/`, **When** `claim-eval` runs with `--cases evals/car/cases --policies evals/car/policies`, **Then** its four cases (COVERED, NOT_COVERED, UNCERTAIN and PARTIAL) are scored with the usual metrics and the set stays separate from the invented default set.
4. **Given** a human runs `claim-eval`, **When** evaluation starts, **Then** it warns that charges may apply and waits for a typed `yes` before any paid call; declining, missing or non-interactive confirmation starts no paid call, and no flag or environment variable bypasses it.
5. **Given** an AI coding agent, **When** it runs development checks, **Then** it does not start a paid evaluation on a human's behalf.
6. **Given** `claim-reset`, **When** it runs against data stored in an older format, **Then** it counts rows with SQL so that data can still be counted and removed.

### Edge Cases

- A header value is present in the model's answer but not in the document (dropped, listed).
- The model returns no coverage, exclusion or condition text at all (retry, then failed extraction).
- An exclusion has no number of its own (falls back to `E1`…, conditions to `S1`…); two sections share an id (made unique).
- The model selects a clause id the policy does not have (invalid answer, UNCERTAIN).
- A waiver condition has several parts and only some are met.
- A claim has two heads (own damage and third-party liability) but one claimed amount.
- A liability limit sits inside the coverage block, which is one clause.
- A policy or claim contains instruction-like text trying to redirect the model.
- A requested claim or policy identifier is unknown, or the configured provider is unavailable.
- A stored READY policy was extracted before the current `extraction_version`.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Removed (the clause-review agent). Validation is a fixed sequence: load (404 first), ensure both documents are extracted, run the code-only eligibility checks, select clauses (one decision-model call), judge (one decision-model call over the selected clauses and the claim facts), then verify in code and compute money. No stage is a tool-using agent. The policy and claim text are untrusted data in every model call; a request that does not fit the model context returns UNCERTAIN with an explanation, never truncated text.
- **FR-002**: The policy extraction MUST copy into fixed sections: identification {insurer, policy_type, policy_number, coverage_type, period}, policyholder {name, date_of_birth, address}, insured_risk {description, identifier}, financial_terms {premium, deductible}, coverage (one verbatim block holding the insuring agreement), exclusions [{clause_id, text}] (clause_id is the exact label at the start of the text, including words such as "Article"), special_conditions [{clause_id, text, effect, deadline}], where `deadline` {amount, unit} is filled only for a condition that requires reporting within a fixed time after the incident, with both values as written in the condition, and extraction_notes. `effect` is one of `limits_coverage`, `waives_deductible`, `modifies_payment`, `other`. The model MUST NOT be asked to segment the whole policy; text outside these sections is not stored.
- **FR-003**: Code MUST verify every extracted value against the unchanged text, tolerating whitespace-only differences, and store the policy's own slice rather than the model's wording. An unverifiable header value MUST be dropped and listed in `dropped_fields`. Unverifiable coverage, exclusion or condition text, or the absence of any such text, MUST be reported as a problem the model is asked to fix.
- **FR-004**: The sections MUST become the clauses that validation uses: `coverage` (kind `coverage`, the whole block), `deductible` (kind `deductible`, from `financial_terms.deductible`), each exclusion (kind `exclusion`) and each special condition (kind `condition`, with its `effect`), under the policy's own ids or `E1`.. / `S1`..; duplicate ids are made unique. A clause's `must_include` MUST be true for exclusion, condition and endorsement kinds or when its text carries a restriction keyword.
- **FR-005**: The claim extraction MUST copy identification {insurer_document, claim_number, policy_number, policy_holder}, incident {incident_date, incident_type, reported_date}, narrative, damage {estimated_damage, items[{description, amount}], third_party, police_report, alcohol_substances} and claimant_statement. Values are verified verbatim or dropped. Code MUST parse dates and money, with the claimed amount taken in this order: submitted, labelled field, single currency figure, with the model's amount only to fill a gap or flag a conflict; code-parsed "Item - ..." lines win over model items. The claimant statement is unverified and MUST NOT be used as evidence.
- **FR-006**: Bounded extraction retries MUST be used when the model's sections cannot be verified. If they still cannot be, extraction MUST be `failed` with an `extraction failed:` error (`ExtractionVerificationError`) and store no unverified clauses. A validation relying on a failed extraction MUST return UNCERTAIN with an explanation, unless the provider is unavailable, in which case the existing 503 applies.
- **FR-007**: A condition that controls only a deductible waiver MUST NOT gate coverage. A condition marked `waives_deductible`, or given the target `deductible_waiver` by the model, never blocks coverage. A satisfied waiver MUST set the deductible to 0 and the payable amount to the claimed amount; an unconfirmed waiver MUST keep the full deductible and add the note "Deductible waiver condition(s) <ids> were not shown to be met, so the full deductible applies."
- **FR-008**: Removed (code verification of model-chosen clause boundaries and the 70% coverage rule). There is no whole-policy segmentation, no coverage percentage and no code splitting.
- **FR-009**: Removed (non-clause segments and classification uncertainty). Policy text outside the fixed sections is simply not stored; the model is not asked to classify it.
- **FR-010**: A stored READY policy without the current `extraction_version` (`CURRENT_EXTRACTION_VERSION = 1`) MUST be re-extracted from its unchanged text before use; stale clauses MUST NOT be used if re-extraction fails. A provider that is unavailable keeps the existing 503.
- **FR-011**: The service MUST preserve the `POST /validate` request and response contract: `decision`, `applicable_coverage`, `applicable_exclusions`, `deductible`, `covered_amount`, `excluded_amount`, `payable_amount`, `evidence`, `confidence`, `context_mode` and `notes`. UNCERTAIN is a successful HTTP 200 decision; unknown ids and unavailable providers keep their existing errors. `POST /policies` returns `extraction_note` in place of the former `segmentation_note`; its `clauses` items keep `clause_id`, `label`, `section`, `kind` and `text`.
- **FR-012**: Every returned policy evidence quote MUST be verifiable against the stored policy text under whitespace-only matching and be returned using the policy's own characters. Unverifiable evidence MUST result in UNCERTAIN with notes.
- **FR-013**: Default automated tests MUST use scripted model clients and invented data and MUST NOT need a model server, API key or paid provider. Scripted results are not measurements of model quality. Hosted-provider tests MUST be explicitly opt-in.
- **FR-014**: Regression tests MUST cover verbatim and dropped header values, retry then failed extraction, claim parsing, clause selection, UNCERTAIN, the deductible waiver and `claim-reset` on old-format data, with invented fixtures. The sample motor policy and its claims are a labelled real-sample set kept in `tests/fixtures/` and `evals/car/`, used only for the opt-in real-API tests and the separate eval set.
- **FR-015**: Policy and claim text MUST be treated as untrusted data and MUST NOT change instructions, decision rules or the response schema.
- **FR-016**: `claim-eval` MUST evaluate labelled cases through the real pipeline and an actual configured model, with the constitution's metrics and local reports. Because Anthropic is a billable hosted provider, a human MUST start the run, and the command MUST warn of charges and require a typed `yes` before any paid call; declined, absent or non-interactive confirmation aborts, and no flag or environment variable bypasses it. AI coding agents MUST NOT start paid evaluations. `evals/car/` is run with `claim-eval --cases evals/car/cases --policies evals/car/policies`.
- **FR-017**: Decision rules in code. UNCERTAIN is first-class: ambiguous wording, partly matching qualifying criteria and missing corroborating evidence yield UNCERTAIN. A multi-part condition with one part clearly not met is `not_satisfied`. PARTIAL needs excluded items, a limit clause with a single amount, or a covered proportion. Deductible and payable amounts exist only for COVERED and PARTIAL, and the model never states or computes money.
- **FR-018**: Clause selection MUST be one decision-model call returning `ClauseSelection {clause_ids, notes}`; its input is the stored clauses, the extracted claim facts, items and claimant statement, plus the full claim text only when a claim field was dropped; an unknown clause id is an invalid answer. The judgment MUST be one decision-model call over only the selected clauses and the extracted claim facts, items and claimant statement, returning a `ReasonerOutput`. The full claim text is not sent to the judgment. The meaning of each answer field and of each allowed value (for example when to choose COVERED or UNCERTAIN) MUST be written once, in the answer classes, and rendered from them into the prompt.

- **FR-019**: A reviewer MUST be able to run the API and the web interface with one command from a clean clone and an Anthropic key: `docker compose up --build` (API on :8000, UI on :8501). The key MUST come from `.env` at run time and MUST NOT enter the image (`.dockerignore` excludes `.env`, `.venv`, `data/`, `reports/`, credentials); stored policies and claims MUST live in a volume. The evaluation MUST be runnable against the running container (`docker compose exec api claim-eval ...`, wrapped by `scripts/run_evals.sh`) and MUST keep the typed-`yes` paid-call gate (FR-016); reports MUST be written to `./reports` on the host. The public API surface is unchanged and the health check uses `/openapi.json`.

### Key Entities

- **Policy**: The original policy text, its verified header fields (insurer, policy_type, coverage_type, holder, holder_date_of_birth, holder_address, policy_number, period, risk_description, risk_identifier, premium_text, deductible_text), `extraction_note`, `extraction_version` and its clauses.
- **Clause**: A section of the policy used by validation: id, label, section, kind, effect (conditions only), text and `must_include`.
- **Claim**: The original claim text and its verified facts: claimant, insurer_document, claim_number, policy_number, incident_type, narrative, third_party, police_report, alcohol_substances, incident and reported dates, claimed amount, items and the unverified claimant statement.
- **Clause Selection**: The ids of the clauses the model found relevant, with notes.
- **Evidence**: A source-verifiable quotation and its clause or field source.
- **Coverage Decision**: The final structured judgment under the existing validation response contract.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In all scripted extraction cases, every stored header value, clause text and claim value is the document's own slice; nothing the model invented is stored.
- **SC-002**: In all synthetic cases with unverifiable coverage, exclusion or condition text, or none at all, extraction is retried and then `failed`, and no confident decision is returned from it.
- **SC-003**: In all synthetic cases where only a deductible-waiver condition is unmet, coverage is not denied for that reason and the full deductible applies with the stated note.
- **SC-004**: All returned policy evidence in the regression suite is traceable to the original policy text under whitespace-only matching.
- **SC-005**: The default suite (566 tests) completes without an API key, model server or paid provider request.
- **SC-006**: Existing `POST /validate` response-contract tests pass for each decision class and for the existing error cases.
- **SC-007**: Removed (introductory-text classification).
- **SC-008**: In all simulated paid-evaluation gate tests, no provider call occurs before an explicit `yes`; declined, absent and non-interactive confirmation result in zero paid calls.
- **SC-009**: The opt-in real-API tests decide the sample car claims as specified in User Story 4 (UNCERTAIN, NOT_COVERED, COVERED with deductible 0); this is checked by a human on request, not by the default suite.

- **SC-010**: `docker compose up --build` starts a healthy API and a UI that renders its three tabs with no import error; the image contains no `.env`; `scripts/run_evals.sh` reaches the typed-`yes` prompt and, without a terminal, cancels before any provider call.

## Assumptions

- The existing ingestion and `POST /validate` contract remain in force except where this feature refines them.
- The original policy and claim remain unchanged; the sections are stored beside them.
- Known limits: the coverage block is one clause, so a liability limit inside it is not applied unless a limit clause states one amount; a claim with two heads (own damage and third-party liability) is decided as one claim with one claimed amount.
- Constitution 5.0.0 (now 6.2.0) allows a clearly labelled real-sample set outside the invented default set (principles VI and VII); the sample set is that set.
- `extraction_version` was not bumped when the condition `deadline` was added, so a policy extracted earlier has no verified deadline and keeps the pattern-match fallback until it is re-extracted.
- Where an extraction or a model answer cannot be verified, the system fails safely rather than inferring missing text.
