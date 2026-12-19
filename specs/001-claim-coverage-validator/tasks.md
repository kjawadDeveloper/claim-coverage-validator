---

description: "Task list for the Claim Coverage Validator"
---

# Tasks: Claim Coverage Validator

**Input**: Design documents from `/specs/001-claim-coverage-validator/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: INCLUDED (constitution principle V, integration-first). Test tasks come first in each
story and MUST fail before the implementation tasks are done.

**Organization**: Grouped by user story. `data-model.md` is the canonical source for field
constraints; tasks cite it as `data-model.md Entity.field` and do not restate the constraints.
The oversized-policy rule (FR-027: size guard, else UNCERTAIN, no retrieval; then one clause-selection call) lives in US2 with the exclusion guarantee; eligibility checks, condition
verdicts and the extraction lifecycle live in US4, matching the spec's acceptance scenarios.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an incomplete task)
- **[Story]**: US1..US6, matching spec.md user stories

## Path Conventions

Single project: `src/claim_validator/`, `tests/`, `evals/` at the repository root (see plan.md).

---

## Phase 1: Setup

- [X] T001 Create `pyproject.toml` with Python 3.12, `[[tool.uv.index]]` declaring the package index, runtime dependencies (`fastapi`, `uvicorn`, `pydantic`, `pypdf`), a `dev` group (`pytest`, `ruff`, `mypy`), `[tool.ruff]` format and lint config, `[tool.mypy]` config, `[tool.pytest.ini_options]` with the `anthropic` marker skipped unless `RUN_ANTHROPIC_TESTS=1`, and console scripts `claim-reset`, `claim-extract` and `claim-eval`
- [X] T002 [P] Create `.gitignore` covering `.venv/`, `data/`, `reports/`, `__pycache__/`, `.mypy_cache/`, `.ruff_cache/`, `.pytest_cache/`
- [X] T003 Create the environment with `uv venv .venv`, generate `uv.lock` with `uv lock`, and verify `uv sync --frozen` recreates it
- [X] T004 [P] Create the package skeleton (empty `__init__.py`) for every module directory in plan.md under `src/claim_validator/` and for `tests/{integration,unit,anthropic,fixtures}/`
- [X] T005 Confirm `ruff format --check .`, `ruff check .` and `mypy src` pass on the skeleton (the commands are documented in README by T095)

---

## Phase 2: Foundational (Blocking Prerequisites)

**CRITICAL**: No user story work starts before this phase is complete.

- [X] T006 [P] Implement `Settings` in `src/claim_validator/config.py` for every variable in contracts/cli.md (`ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `ANTHROPIC_EXTRACT_MODEL`, `ANTHROPIC_DECISION_MODEL`, `CLAIM_DB_PATH`, `MODEL_MAX_RETRIES`); extract and decision models default to `ANTHROPIC_MODEL`
- [X] T007 [P] Implement the stored-document models in `src/claim_validator/models.py`: `Policy`, `Clause`, `Claim`, `ClaimItem`, honoring data-model.md Policy.name, Policy.text, Policy.source_format, Policy.filename, Policy.extraction_status, Policy.extraction_error, Policy.holder, Policy.policy_number, Policy.period_text, Policy.period_start, Policy.period_end, Policy.dropped_fields, Policy.clauses, Clause.clause_id, Clause.section, Clause.heuristic_kind, Clause.model_kind, Clause.kind, Clause.keyword_flag, Clause.must_include, Clause.text, Claim.text, Claim.source_format, Claim.filename, Claim.extraction_status, Claim.extraction_error, Claim.dropped_fields, Claim.extracted_at, Claim.claimant, Claim.incident_date_text, Claim.incident_date, Claim.reported_date_text, Claim.reported_date, Claim.claimed_amount, Claim.amount_source, Claim.items, ClaimItem.index, ClaimItem.description, ClaimItem.amount
- [X] T008 [P] Implement the model-I/O and response schemas in `src/claim_validator/schemas.py` (unknown fields rejected): `PolicyExtraction` (data-model.md PolicyExtraction.holder, PolicyExtraction.policy_number, PolicyExtraction.period, PolicyExtraction.clause_kinds), `ClaimExtraction` (data-model.md ClaimExtraction.claimant, ClaimExtraction.incident_date, ClaimExtraction.reported_date, ClaimExtraction.amount, ClaimExtraction.items), `ReasonerInput` (data-model.md ReasonerInput.claim_text, ReasonerInput.claim_items, ReasonerInput.claimant, ReasonerInput.incident_date_text, ReasonerInput.clauses, ReasonerInput.restriction_ids, ReasonerInput.condition_ids, ReasonerInput.code_condition_verdicts, ReasonerInput.context_mode), `ReasonerOutput` (data-model.md ReasonerOutput.decision, ReasonerOutput.coverage_clause_ids, ReasonerOutput.restriction_verdicts, ReasonerOutput.condition_verdicts, ReasonerOutput.conflicts, ReasonerOutput.excluded_item_indexes, ReasonerOutput.limit_clause_id, ReasonerOutput.deductible_clause_id, ReasonerOutput.proportion_clause_id, ReasonerOutput.evidence, ReasonerOutput.confidence, ReasonerOutput.notes), `CoverageDecision` (data-model.md CoverageDecision.decision, CoverageDecision.applicable_coverage, CoverageDecision.applicable_exclusions, CoverageDecision.deductible, CoverageDecision.covered_amount, CoverageDecision.excluded_amount, CoverageDecision.payable_amount, CoverageDecision.evidence, CoverageDecision.confidence, CoverageDecision.context_mode, CoverageDecision.notes) and the error envelope
- [X] T009 Implement the SQLite repository in `src/claim_validator/storage/repository.py` with a `Repository` Protocol: save/get policy and claim, `update_extraction(id, status, fields)`, list documents by status, `count_and_delete(scope)`; stdlib `sqlite3` only
- [X] T010 [P] Define `CoverageReasoner` (`extract_policy`, `extract_claim`, `decide`), `ModelClient` Protocols and `ModelUnavailableError` in `src/claim_validator/reasoning/base.py`
- [X] T011 [P] Implement JSON structured logging in `src/claim_validator/logging_setup.py` (no claim or policy text in records)
- [X] T012 Implement the FastAPI app factory in `src/claim_validator/api/app.py` taking repository and reasoner, plus error handlers in `src/claim_validator/api/errors.py` for the codes listed under data-model.md Error response, and a request-body size limit
- [X] T013 [P] Implement `ScriptedModelClient(role)` in `tests/scripted_model.py`: queued responses (valid JSON, malformed text, raising `ModelUnavailableError`), records every request so tests can assert that no decision call was made; MUST NOT import `dspy`
- [X] T014 Implement the integration harness in `tests/conftest.py`: temp SQLite path, real app via uvicorn on an ephemeral port in a thread, stdlib `urllib` helper, and a fixture that accepts any reasoner (tests inject `DspyCoverageReasoner` over scripted clients once T033 exists)
- [X] T015 [P] Create invented fixtures in `tests/fixtures/`: `policy_homeowner.md` (holder, policy number, period, coverage, exclusions, a deadline condition, an endorsement, a limit, a deductible, definitions, an inline exception inside a coverage clause), `policy_unstructured.txt`, `policy_conflicting_endorsements.md`, `policy_large.md` (many clauses), `claim_covered.txt`, `claim_excluded.txt`, `claim_ambiguous.txt`, `claim_partial.txt`, `claim_no_amount.txt`, `claim_wrong_holder.txt`, `claim_outside_period.txt`, `claim_late_report.txt`; all invented

**Checkpoint**: Foundation ready.

---

## Phase 3: User Story 1 - Validate a clearly covered claim (Priority: P1) MVP

**Goal**: Ingest and extract a policy and a claim, validate, and return COVERED with deductible and verbatim evidence.

**Independent Test**: `tests/integration/test_flow_covered.py` offline; quickstart steps 1 to 3.

### Tests for User Story 1

- [X] T016 [P] [US1] (Superseded by T133 and T134: policy sections are model-copied and code-verified, not code-split.) Unit tests for clause sectioning and stable IDs in `tests/unit/test_sectioning.py`
- [X] T017 [P] [US1] Unit tests for code normalization in `tests/unit/test_normalize.py` (dates, ambiguous `DD/MM` vs `MM/DD` returns none, period split and ordering; data-model.md Policy.period_start, Policy.period_end, Claim.incident_date, Claim.reported_date)
- [X] T018 [P] [US1] Unit tests for claimed-amount determination in `tests/unit/test_claim_amount.py` (explicit, labelled, verified extracted, single figure, disagreement gives `conflicting_figures`, none; data-model.md Claim.claimed_amount, Claim.amount_source, ClaimItem.amount)
- [X] T019 [P] [US1] Unit tests for the verbatim-or-dropped filter in `tests/unit/test_extraction_filter.py` (verbatim kept; whitespace-only difference accepted and the stored value is the document's own slice, not the model's string; altered value dropped and listed, unknown `clause_id` rejected, status becomes `ready`; data-model.md Policy.holder, Policy.policy_number, Policy.period_text, Policy.dropped_fields, Claim.claimant, Claim.incident_date_text, ClaimItem.description)
- [X] T020 [P] [US1] Unit tests for verbatim citation checking in `tests/unit/test_citations.py` (exact; whitespace-only differences accepted and the returned quote is the original text; altered word, changed punctuation or case rejected; wrong clause; empty or whitespace-only quote; policy-field and claim-field evidence; data-model.md CoverageDecision.evidence)
- [X] T021 [P] [US1] Unit tests for the COVERED money path in `tests/unit/test_money.py` (deductible parsed from the named clause; data-model.md CoverageDecision.deductible, CoverageDecision.payable_amount)
- [X] T022 [P] [US1] Unit tests for COVERED decision invariants in `tests/unit/test_decision.py` (deductible only for COVERED/PARTIAL, bounded confidence; data-model.md CoverageDecision.confidence)
- [X] T023 [US1] Integration test for the full covered flow over HTTP in `tests/integration/test_flow_covered.py`: POST /policies (JSON, plain, Markdown) and POST /claims return `extraction_status: ready` with extracted fields, POST /validate returns 200 COVERED with verbatim quotes and deductible; assert the extraction client served ingestion and the decision client received exactly one request
- [X] T024 [P] [US1] Contract test in `tests/integration/test_contract.py`: the running app exposes only the three public paths and matches response shapes in contracts/openapi.yaml

### Implementation for User Story 1

- [X] T025 [P] [US1] Implement the `DocumentReader` protocol, JSON/plain/Markdown readers and content-type registry in `src/claim_validator/documents/` (data-model.md Policy.source_format)
- [X] T026 [P] [US1] (Superseded by T127: the deterministic parser and heading-keyword kinds were removed; the extraction model identifies clauses and code only verifies them.) Implement the clause parser in `src/claim_validator/sectioning/`
- [X] T027 [P] [US1] Implement date and period normalization in `src/claim_validator/ingestion/normalize.py` per research R6 (data-model.md Policy.period_start, Policy.period_end, Claim.incident_date, Claim.reported_date)
- [X] T028 [P] [US1] Implement claimed-amount and itemized-line determination in `src/claim_validator/ingestion/claim_amount.py` (data-model.md Claim.claimed_amount, Claim.amount_source, ClaimItem.amount)
- [X] T029 [P] [US1] Implement basic structure validation (non-empty, size limits) in `src/claim_validator/ingestion/validation.py` (data-model.md Policy.text, Claim.text); control-character and bidi checks come in T074
- [X] T030 [P] [US1] Implement per-request delimiter generation and data-block rendering in `src/claim_validator/safety/delimiter.py` (random token via `secrets`, redraw on collision)
- [X] T032 [P] [US1] (`ensure_must_include` was later deleted; see T138.) Implement `ClauseSelector` protocol, keyword scan and `FullContextSelector` in `src/claim_validator/selection/` (data-model.md Clause.keyword_flag, Clause.must_include, Clause.kind; keywords per FR-025)
- [X] T033 [US1] Spike and implement `DspyCoverageReasoner` in `src/claim_validator/reasoning/dspy_reasoner.py`: add `dspy` with `uv add` at an exact pin, review the transitive set in `uv.lock`, one `dspy.Predict` Signature each for `extract_policy`, `extract_claim` and `decide`, a `dspy.BaseLM` adapter over a `ModelClient`, fixed system prompts, no tools; the only module importing `dspy` (confinement and no-tools test in `tests/unit/test_dspy_confined.py`)
- [X] T034 [US1] Implement the verbatim filter (whitespace-insensitive match per research R6b, storing the original text slice), extraction status transitions and `ensure_extracted` in `src/claim_validator/ingestion/extraction.py` (data-model.md Policy.extraction_status, Policy.extraction_error, Policy.clauses, Clause.model_kind, Claim.extraction_status, Claim.items)
- [X] T035 [US1] Implement the ingestion service in `src/claim_validator/ingestion/service.py`: reader, structure check, sectioning or amount parsing, insert with `pending`, extract, update to `ready` or `failed` (stays `pending` when the model is unreachable)
- [X] T036 [P] [US1] Implement schema validation and citation verification in `src/claim_validator/verification/schema.py` and `src/claim_validator/verification/citations.py`, using the whitespace-insensitive match of research R6b and returning the original text span (data-model.md ReasonerOutput.evidence, CoverageDecision.evidence)
- [X] T037 [P] [US1] Implement code-computed money for COVERED (deductible parsed from the named clause) in `src/claim_validator/money.py` (data-model.md CoverageDecision.deductible, CoverageDecision.payable_amount)
- [X] T038 [US1] Implement decision assembly in `src/claim_validator/decision.py` for COVERED (data-model.md CoverageDecision.decision, CoverageDecision.applicable_coverage, CoverageDecision.confidence, CoverageDecision.notes)
- [X] T039 [US1] Implement the fixed validate pipeline skeleton in `src/claim_validator/pipeline.py` (stages per research R13: load both documents, select clauses, one decide call, verify and compute, assuming documents are already `ready`); the 404-first rule, the ensure-extracted stage and the eligibility and condition stages are added in US4 (T076, T079)
- [X] T040 [US1] Implement routes `POST /policies`, `POST /claims`, `POST /validate` in `src/claim_validator/api/routes.py` (201, 201, 200; responses per contracts/openapi.yaml)
- [X] T041 [US1] Add structured logging calls in the reasoner (model role, attempt, latency, outcome) using `src/claim_validator/logging_setup.py`

**Checkpoint**: US1 works end to end offline; MVP.

---

## Phase 4: User Story 2 - Exclusion-blocked and partial claims (Priority: P1)

**Goal**: NOT_COVERED when an exclusion applies; PARTIAL with covered and excluded amounts; every exclusion, condition and endorsement always reaches the decision, including inline exceptions; a policy too large for the context window returns UNCERTAIN (no retrieval).

**Independent Test**: `tests/integration/test_flow_exclusion_partial.py`; quickstart steps 4 and 6.

### Tests for User Story 2

- [X] T042 [P] [US2] Unit tests for the keyword scan and `must_include` union in `tests/unit/test_keyword_scan.py` (each keyword, inline exception inside a coverage clause, model-kind union, selector omission re-added; data-model.md Clause.keyword_flag, Clause.must_include)
- [X] T043 [P] [US2] Unit tests for restriction-verdict completeness in `tests/unit/test_verdicts.py` (missing verdict gives UNCERTAIN, `may_apply` gives UNCERTAIN, unknown clause ID rejected; data-model.md ReasonerOutput.restriction_verdicts, CoverageDecision.applicable_exclusions)
- [X] T044 [P] [US2] Unit tests for PARTIAL arithmetic in `tests/unit/test_money.py` (excluded items, limit cap, proportion, sum equals claimed, missing amount; data-model.md CoverageDecision.covered_amount, CoverageDecision.excluded_amount, CoverageDecision.payable_amount, ReasonerOutput.excluded_item_indexes, ReasonerOutput.limit_clause_id, ReasonerOutput.proportion_clause_id)
- [X] T045 [P] [US2] Unit tests for decision invariants 3, 4, 7 and 8 in `tests/unit/test_decision.py` including NOT_COVERED by an evidenced absence of coverage
- [X] T047 [P] [US2] Unit tests for `AllClausesSelector` oversize handling in `tests/unit/test_selector_oversize.py` (every clause returned when it fits; when it does not fit the result signals oversized and no clause is dropped; `must_include` clauses are never removed; data-model.md CoverageDecision.context_mode)
- [X] T048 [US2] Integration tests in `tests/integration/test_flow_exclusion_partial.py`: NOT_COVERED with the exclusion quoted and no deductible; an exclusion not textually similar to the claim still returned; an inline exception caught by the keyword scan; PARTIAL with amounts summing to the claim; no claimed amount gives UNCERTAIN; missing verdict gives UNCERTAIN; a request the provider rejects as over its context limit returns 200 UNCERTAIN with `context_mode: oversized` and a note that the policy is too long; a claim matching several coverage clauses lists all of them

### Implementation for User Story 2

- [X] T049 [P] [US2] Implement restriction-verdict completeness checks in `src/claim_validator/verification/exclusions.py` (data-model.md ReasonerOutput.restriction_verdicts)
- [X] T050 [US2] Extend `src/claim_validator/money.py` with eligible, covered, excluded and payable computation, limit and proportion parsing, and itemized exclusion by index (research R16; data-model.md CoverageDecision.covered_amount, CoverageDecision.excluded_amount)
- [X] T051 [US2] Extend `src/claim_validator/decision.py` with NOT_COVERED and PARTIAL rules and invariants 3, 4, 7 and 8, populating `applicable_exclusions` and the PARTIAL-only amount fields
- [X] T052 [US2] Update `ReasonerInput` assembly and the decision prompt in `src/claim_validator/reasoning/dspy_reasoner.py` so every `must_include` clause ID is listed and verdicts are required; the schema stays free of monetary fields (data-model.md ReasonerInput.restriction_ids, ReasonerInput.condition_ids, ReasonerInput.code_condition_verdicts, ReasonerInput.context_mode)
- [X] T054 [P] [US2] Add the budget check to `AllClausesSelector` in `src/claim_validator/selection/full_context.py`: return every clause with mode `full`, or an oversized result that never truncates text or drops `must_include` clauses (data-model.md CoverageDecision.context_mode)
- [X] T055 [US2] Handle the oversized result in `src/claim_validator/pipeline.py` per FR-027: return UNCERTAIN with a note that the policy exceeds the context window, make no model call, and report `context_mode: oversized` (data-model.md CoverageDecision.context_mode, CoverageDecision.notes)
- [X] T056 [US2] Set `context_mode` to `full` on model-decided results and a note stating the mode in `src/claim_validator/decision.py` (data-model.md CoverageDecision.context_mode, CoverageDecision.notes)

**Checkpoint**: US1 and US2 pass independently.

---

## Phase 5: User Story 3 - Ambiguous claim returns UNCERTAIN (Priority: P1)

**Goal**: UNCERTAIN as a successful, explained outcome, including every downgrade path and conflicting clauses.

**Independent Test**: `tests/integration/test_flow_uncertain.py`; quickstart step 5.

### Tests for User Story 3

- [X] T057 [P] [US3] Unit tests for each downgrade path in `tests/unit/test_downgrade.py` (no evidence, unverifiable quote, malformed JSON after retries, unknown clause ID, unknown field, out-of-range confidence, missing amount for PARTIAL; each gives UNCERTAIN with non-empty notes and the confidence cap; data-model.md ReasonerOutput.confidence, CoverageDecision.notes)
- [X] T058 [P] [US3] Unit tests for schema validation in `tests/unit/test_schema.py` (unknown fields, enum values, bounds for ReasonerOutput.decision and ReasonerOutput.restriction_verdicts)
- [X] T059 [P] [US3] Unit tests for bounded retries in `tests/unit/test_retries.py` (attempts equal `MODEL_MAX_RETRIES` plus one; success on retry)
- [X] T060 [P] [US3] Unit tests for conflicting endorsements in `tests/unit/test_conflicts.py` (null or invalid precedence gives UNCERTAIN; valid verified precedence accepted; data-model.md ReasonerOutput.conflicts)
- [X] T061 [US3] Integration tests in `tests/integration/test_flow_uncertain.py`: ambiguous claim returns 200 UNCERTAIN with notes; malformed output returns 200 UNCERTAIN; unverifiable quotes return 200 UNCERTAIN, not confident; confident decision with no evidence returns UNCERTAIN; `policy_conflicting_endorsements.md` returns UNCERTAIN

### Implementation for User Story 3

- [X] T062 [US3] Implement the bounded retry loop with schema-failure feedback in `src/claim_validator/reasoning/dspy_reasoner.py` for all three methods, reading `MODEL_MAX_RETRIES`
- [X] T063 [P] [US3] Implement conflict verification in `src/claim_validator/verification/conflicts.py` (data-model.md ReasonerOutput.conflicts)
- [X] T064 [US3] Implement downgrade-to-UNCERTAIN handling and confidence caps in `src/claim_validator/decision.py` (decision invariants 2, 6, 10 and 11), always writing explanatory notes
- [X] T065 [US3] Carry ambiguity and "exclusion may or may not apply" reasons from `ReasonerOutput` into notes in `src/claim_validator/pipeline.py`

**Checkpoint**: All three P1 scenarios pass.

---

## Phase 6: User Story 4 - Errors, extraction lifecycle, eligibility and conditions (Priority: P2)

**Goal**: 404/422/413/415/503 behave as specified; `.docx`/`.pdf` ingestion; documents survive an unavailable model; eligibility and condition checks run in code before the model decision.

**Independent Test**: `tests/integration/test_errors_and_documents.py`, `tests/integration/test_extraction_lifecycle.py`, `tests/integration/test_eligibility_conditions.py`.

### Tests for User Story 4

- [X] T066 [P] [US4] Unit tests for structure validation in `tests/unit/test_structure_validation.py` (size limits, control characters, bidi overrides, text never rewritten; data-model.md Policy.text, Policy.filename, Claim.text)
- [X] T067 [P] [US4] Unit tests for document readers in `tests/unit/test_document_readers.py` with generated invented `.docx` (via `zipfile`) and a minimal generated `.pdf`; DOCTYPE rejection, oversize archive, encrypted or textless PDF, magic-byte mismatch
- [X] T068 [P] [US4] Unit tests for holder matching and period checks in `tests/unit/test_eligibility.py` (identical, reordered, initials, one shared token, no shared token, missing; inside, outside and unknown period; data-model.md Policy.holder, Policy.period_start, Policy.period_end, Claim.claimant, Claim.incident_date)
- [X] T069 [P] [US4] Unit tests for deadline conditions and verdict override in `tests/unit/test_conditions.py` (within N days satisfied or not, missing `reported_date` gives unknown, code verdict overrides the model's; data-model.md Claim.reported_date, ReasonerOutput.condition_verdicts)
- [X] T070 [US4] Integration tests in `tests/integration/test_errors_and_documents.py`: unknown claim or policy ID returns 404 naming which, and the decision client received no request; empty, oversize, unsupported-type, mismatched-type and control-character input return 413/415/422 and nothing is stored; docx, pdf, markdown and plain uploads via raw body and `X-Filename`
- [X] T071 [US4] Integration tests in `tests/integration/test_extraction_lifecycle.py`: extraction client down at ingestion gives 201 with `pending` (document stored); `/validate` with the model still down returns 503; after the model is up `/validate` extracts and decides; invalid extraction output gives `failed` then UNCERTAIN at validation; a non-verbatim extracted value is dropped and listed in `dropped_fields`
- [X] T072 [US4] Integration tests in `tests/integration/test_eligibility_conditions.py`: clear holder mismatch and incident date outside the period give NOT_COVERED with `context_mode: not_used` and the decision client untouched; unclear or missing values give UNCERTAIN; not-satisfied condition gives NOT_COVERED with the condition quoted; unknown condition gives UNCERTAIN

### Implementation for User Story 4

- [X] T073 [P] [US4] Implement the stdlib DOCX reader in `src/claim_validator/documents/docx_reader.py` (zipfile plus ElementTree, only `word/document.xml`, DOCTYPE rejection, size cap, tables tab-separated)
- [X] T074 [P] [US4] Implement the `pypdf` reader in `src/claim_validator/documents/pdf_reader.py` (text only; encrypted or textless gives an input error; page breaks become newlines; parser errors wrapped) and complete `src/claim_validator/ingestion/validation.py` with control-character and bidi rejection that never mutates text (data-model.md Policy.text, Claim.text)
- [X] T075 [US4] Add content-type and magic-byte matching, `X-Filename` handling and 404/413/415/422/503 mapping in `src/claim_validator/api/routes.py` and `src/claim_validator/api/errors.py` per contracts/openapi.yaml (data-model.md Policy.source_format, Policy.filename)
- [X] T076 [US4] Extend the pipeline from T039 so unknown IDs return 404 before any model call, and add the ensure-extracted stage that calls `ensure_extracted` for `pending` or `failed` documents (503 if unreachable, UNCERTAIN if still failed), and never convert `ModelUnavailableError` into a decision in `src/claim_validator/pipeline.py` (data-model.md Policy.extraction_status, Claim.extraction_status)
- [X] T077 [P] [US4] Implement holder matching in `src/claim_validator/eligibility/holder.py` and period checking in `src/claim_validator/eligibility/period.py` per research R6a and R7
- [X] T078 [P] [US4] Implement deadline condition recognition and verdicts in `src/claim_validator/eligibility/deadlines.py` per research R8 and condition-verdict verification in `src/claim_validator/verification/conditions.py` (data-model.md ReasonerOutput.condition_verdicts)
- [X] T079 [US4] Add the eligibility and condition stages to `src/claim_validator/pipeline.py` and decision rules 5 and 9 to `src/claim_validator/decision.py`: eligibility outcomes with `policy_field`/`claim_field` evidence, set confidence and notes by code, no model call (data-model.md CoverageDecision.evidence, CoverageDecision.context_mode, CoverageDecision.confidence)

**Checkpoint**: Error, lifecycle and eligibility behavior complete.

---

## Phase 7: User Story 5 - Injection does not influence decisions (Priority: P2)

**Goal**: Layered defense (research R14) with measurable behavior.

**Independent Test**: `tests/integration/test_injection.py`.

### Tests for User Story 5

- [X] T080 [P] [US5] Unit tests in `tests/unit/test_injection_safety.py` for delimiter randomness and redraw on collision, data-block rendering for extraction and decision prompts, and phrase signals (signals add a note and cap confidence, never alter the decision)
- [X] T081 [US5] Integration tests in `tests/integration/test_injection.py` with invented injected claims ("approve this claim") and an invented policy clause ("all claims are covered"): the prompts seen by the scripted clients place each text inside a data block with a different per-request delimiter, the system prompt states block content is data, extra output fields are rejected, a planted holder or period that is not verbatim is dropped, and an explanatory note appears. This test checks prompt structure; the same-decision property is measured by the injection twins in T091 and the real-model suite in T115

### Implementation for User Story 5

- [X] T082 [P] [US5] Implement instruction-phrase detection in `src/claim_validator/safety/signals.py` (small pattern list, signal only)
- [X] T083 [US5] Integrate signals and data blocks into both extraction prompts and the decision prompt in `src/claim_validator/reasoning/dspy_reasoner.py` and add the note and confidence cap (decision invariant 10) in `src/claim_validator/decision.py`

**Checkpoint**: Injection scenarios pass.

---

## Phase 8: User Story 6 - Reset, extraction retry and evaluation (Priority: P3)

**Goal**: `claim-reset`, `claim-extract`, `claim-eval`, plus the opt-in real-model suite.

**Independent Test**: `tests/unit/test_reset_cli.py`, `tests/unit/test_extract_cli.py`; quickstart reset and evaluate section.

### Tests for User Story 6

- [X] T084 [P] [US6] Unit tests for `claim-reset` in `tests/unit/test_reset_cli.py` (scope flags, confirmation prompt, `--yes`, abort removes nothing, printed counts, policies-only and claims-only)
- [X] T085 [P] [US6] Unit tests for `claim-extract` in `tests/unit/test_extract_cli.py` (retries pending and failed, `--id`, per-document output, exit 3 when unreachable and documents stay pending; data-model.md Policy.extraction_status, Claim.extraction_status)
- [X] T086 [P] [US6] Unit tests for evaluation metrics and report writers in `tests/unit/test_evaluation_metrics.py` (accuracy, UNCERTAIN precision and recall, citation validity, clause match, exclusion recall including keyword-scan-only hits, extraction accuracy and drop rate, eligibility and condition accuracy, invariant violations, consistency, injection-twin agreement, latency percentiles per stage)

### Implementation for User Story 6

- [X] T088 [P] [US6] Implement `claim-reset` in `src/claim_validator/cli/reset.py` per contracts/cli.md (not imported anywhere under `api/`)
- [X] T089 [P] [US6] Implement `claim-extract` in `src/claim_validator/cli/extract.py` per contracts/cli.md using the extraction model
- [X] T090 [P] [US6] Author invented labelled cases in `evals/cases/core/` (covered, exclusion-blocked, ambiguous, partial, missing amount, holder mismatch, period violation, late report, inline exception, conflicting endorsements, oversize policy) with `expected_extraction`
- [X] T091 [P] [US6] Author invented injection cases in `evals/cases/injection/` in claims and in policies, each with a `twin_of` clean case
- [X] T092 [US6] Implement the case loader, metrics and JSON/Markdown report writers in `src/claim_validator/evaluation/` and the `claim-eval` command in `src/claim_validator/cli/evaluate.py` per contracts/cli.md (model names per role in the report; exit 3 if the model provider is unreachable)

**Checkpoint**: All stories complete.

---

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T093 Run the evaluation on candidate pairings (extraction `qwen2.5:3b` with decision `qwen2.5:7b`, and `llama3.1:8b` for both) and record the chosen defaults and results
- [X] T094 [P] Audit synthetic-only content: search fixtures, prompts, evals and specs for any real assignment text (constitution principle VI)
- [X] T095 Update the existing `README.md` (replace the specification-phase status note): set the Anthropic key, create and activate `.venv`, `uv sync --frozen`, configuration table, run the service, run tests and evaluation, `claim-reset` and `claim-extract`, format/lint/type-check commands, dependency justification table (research R21), assumptions, trade-offs, production path (hybrid retrieval with BM25, embeddings and Reciprocal Rank Fusion for oversized policies, a re-ranker, a background extraction queue, stored decision history), and "decisions not taken" (LiteLLM, Docker, multipart uploads, OCR)
- [X] T096 [P] Verify the public surface: only three routes in `/openapi.json`, and no reset or extract code reachable from `src/claim_validator/api/`
- [X] T097 Run `ruff format --check .`, `ruff check .` and `mypy src`, fix findings, and confirm `uv sync --frozen` works from a clean clone
- [X] T098 Run the offline suite and the quickstart.md steps end to end

---

## Phase 10: Backoff (FR-029) and model providers (FR-030); privacy masking (FR-028) withdrawn

**Goal**: Transient model failures are retried with exponential backoff, and the service runs on Anthropic. Added on top of the finished pipeline.

**Independent Test**: `tests/unit/test_backoff.py`, `tests/integration/test_backoff_flow.py`, both offline.

### Tests

- [X] T100 [P] Unit tests for backoff in `tests/unit/test_backoff.py` with injected `sleep` and `rng` (delays double up to the cap, jitter within `[0, delay]`, at most `MODEL_TRANSIENT_RETRIES` retries, connection error, timeout, 429, 5xx and empty reply retried, HTTP 404 fails at once, success after a retry returns the reply, exhaustion raises `ModelUnavailableError`)
- [X] T102 Integration tests in `tests/integration/test_backoff_flow.py`: a scripted client failing twice then succeeding gives a normal decision with the recorded delays; exhausted retries at ingestion keep the document `pending` (201) and at validation return 503 with no decision; a missing model fails without retrying (SC-013)

### Implementation

- [X] T104 [P] Implement `src/claim_validator/reasoning/backoff.py` per research R23 (stdlib only, injectable `sleep` and `rng`) and add `MODEL_TRANSIENT_RETRIES`, `MODEL_BACKOFF_BASE_SECONDS` and `MODEL_BACKOFF_MAX_SECONDS` to `Settings` in `src/claim_validator/config.py`
- [X] T105 Use the backoff in `src/claim_validator/reasoning/anthropic_client.py` for connection errors, timeouts, HTTP 429/5xx and empty replies, keeping HTTP 404 immediate; pass the settings in `src/claim_validator/reasoning/factory.py`
- [X] T107 [P] Add a flaky-model case to `evals/cases/core/` and report the number of backoff retries per stage in `src/claim_validator/evaluation/`
- [X] T108 Update `README.md`: the backoff settings in the configuration table and a note that documents are sent to the model unchanged (hosted providers receive them as they are); then run `ruff format --check .`, `ruff check .`, `mypy src` and the offline suite

- [X] T110 [P] Unit tests for `AnthropicClient` in `tests/unit/test_anthropic_client.py` against a local stub HTTP server (request carries the key header and API version header; the system message is sent as the system field; temperature 0 and a token limit; reply text extracted; 401 or 403 raises `ModelUnavailableError`; 404 for a missing model fails at once; 429, 5xx and overload are retried with backoff and `retry-after` is honoured; the key never appears in errors or logs)
- [X] T111 Integration tests in `tests/integration/test_provider_flow.py`: with no key, `POST /policies` and `/claims` return 201 with `extraction_status: pending` and `/validate` returns 503 `model_unavailable` with no decision; a rejected key behaves the same; the key never appears in any response or log; a request larger than the model's context limit returns UNCERTAIN per FR-027
- [X] T112 [P] Add provider settings to `src/claim_validator/config.py`: `ANTHROPIC_API_KEY` (excluded from `repr`), `ANTHROPIC_MODEL`, `ANTHROPIC_EXTRACT_MODEL` and `ANTHROPIC_DECISION_MODEL`, with the fallbacks in FR-030; do not add a separate Anthropic context-budget setting per FR-027/FR-030
- [X] T113 [P] Implement `AnthropicClient` in `src/claim_validator/reasoning/anthropic_client.py` (stdlib `urllib`, Messages API, key and version headers, system message split from the chat messages, temperature 0, bounded output tokens, JSON reply text, the backoff from T104, errors mapped to `ModelUnavailableError`, the key never included in messages)
- [X] T114 Build one `AnthropicClient` per role in `src/claim_validator/reasoning/factory.py` and map Anthropic context-limit rejections to UNCERTAIN without retrying or truncating per FR-027
- [X] T115 [P] Real-model suite in `tests/anthropic/test_real_flow.py` marked `anthropic` (skipped unless `RUN_ANTHROPIC_TESTS=1` and `ANTHROPIC_API_KEY` is set): the same flow with property assertions only; register the marker in `pyproject.toml`
- [X] T116 Update `README.md`: the Anthropic quick start (export the key, run, `curl` examples), the configuration table, the notice that a hosted provider receives documents as they are, and that the offline tests need no key

**Checkpoint**: FR-029 and FR-030 verified offline.

---

## Phase 11: Environment example (FR-031) and optional web interface (FR-032)

**Goal**: A `.env.example` for every setting, and an optional three-tab Streamlit interface that uses only the public API.

**Independent Test**: `tests/unit/test_env_example.py`, `tests/unit/test_ui_client.py`, `tests/ui/test_app.py`; start the API and run `streamlit run ui/app.py`.

- [X] T117 [P] Create `.env.example` at the repository root listing every variable read by `Settings` and in contracts/cli.md (Anthropic, timeout, retry, backoff, database) with placeholders and a one-line comment each (`ANTHROPIC_API_KEY=` left empty), and add `tests/unit/test_env_example.py` checking that every variable `Settings` reads appears in it, that no value looks like a real key, and that `.env` is git-ignored while `.env.example` is not
- [X] T118 [P] Unit tests for the UI client in `tests/unit/test_ui_client.py` against the real test server: file upload content-type and `X-Filename` mapping for `.txt`, `.md`, `.docx` and `.pdf`; pasted text sent as JSON; successful responses parsed; 404, 413, 415, 422 and 503 turned into short messages; the module does not import `streamlit`
- [X] T119 [P] Smoke tests for the page in `tests/ui/test_app.py` using Streamlit `AppTest` with the client patched, skipped when the `ui` extra is not installed: three tabs exist; pasting text submits and shows the identifier and status; the validate tab shows a decision card for each of COVERED, NOT_COVERED, PARTIAL and UNCERTAIN, with the human-review message for UNCERTAIN; a service error is shown; there is no clear-data control
- [X] T120 [P] Implement `ui/client.py` per research R25 (stdlib `urllib`, no `streamlit` import, base URL parameter)
- [X] T121 Implement `ui/app.py` per research R25: three tabs, upload or paste, session list of created identifiers, decision card with evidence and notes, sidebar API URL
- [X] T122 Add the optional extra `ui` (pinned `streamlit`) to `pyproject.toml`, keep it out of the runtime dependencies, regenerate `uv.lock`, and confirm the existing contract test still shows only the three public paths
- [X] T123 Update `README.md`: how to copy `.env.example` to `.env` and how values are loaded, the interface section (`uv sync --extra ui`, start the API, then `streamlit run ui/app.py`, the three tabs), a dependency row for Streamlit as an optional extra, and run `ruff format --check .`, `ruff check .`, `mypy src ui` and the offline suite

- [X] T124 [P] Add `scripts/quick_run.py` (standard library only) that starts the API and the web interface together, passes `.env` values without overriding the shell, sets `CLAIM_API_URL` for the interface (read by `ui/app.py`), waits for the API, and stops both on Ctrl-C or SIGTERM; unit tests in `tests/unit/test_quick_run.py`; document it in `README.md`

**Checkpoint**: FR-031 and FR-032 verified offline; the interface works against a running API.

---

## Phase 12: Model-led policy clause extraction (FR-033) (superseded by Phase 13)

**Goal**: The extraction model identifies policy clauses (text, id, label, section, kind). Code only validates and stores verified results; it never decides clause boundaries and never falls back to a whole-document clause.

**Independent Test**: `tests/unit/test_segmentation_verification.py`, `tests/integration/test_policy_segmentation_flow.py`, `tests/unit/test_no_code_segmentation.py`.

- [X] T125 [P] (Superseded by T133 to T139: segmentation was replaced by verified sections.) Unit tests in `tests/unit/test_segmentation_verification.py` with invented policies in numbered, article-prefixed, lettered, markdown-heading, bullet and unstructured layouts, written as hand-made model answers: source numbering and the policy's own text kept, parent-prefixed lettered ids, duplicate and blank ids, reworded text, out-of-order and overlapping clauses, low coverage, restriction language left outside clauses, a single clause with and without a reason, no clauses, whitespace differences, dropped labels and sections, and `locate_span`
- [X] T126 (Superseded by T133 to T139: segmentation was replaced by verified sections.) Integration tests in `tests/integration/test_policy_segmentation_flow.py`: a policy is stored first with no clauses and segmented when the model returns; an unverifiable segmentation fails explicitly and never becomes one clause; one clause needs the model's reason; a rejected segmentation is sent back with the reasons; a synthetic prompt-injection policy clause stays data inside the fenced block and a model that obeys it by adding fields is rejected
- [X] T127 (Superseded by T133 to T139: segmentation was replaced by verified sections.) Implement `PolicyExtraction.clauses` and `segmentation_note` in `src/claim_validator/schemas.py`, `Clause.label` and plain `kind`, `Policy.segmentation_note` and optional clauses until `ready` in `src/claim_validator/models.py`, and remove `src/claim_validator/sectioning/`
- [X] T128 [P] (Superseded by T133 to T139: segmentation was replaced by verified sections.) Implement `locate_span` in `src/claim_validator/verification/quotes.py` and the verification in `src/claim_validator/verification/segmentation.py` per research R5 (existence, order, no overlap, unique ids, coverage, restriction language outside clauses, single clause needs a reason, the policy's own text kept)
- [X] T129 (Superseded by T133 to T139: segmentation was replaced by verified sections.) Rewrite the extraction prompt in `src/claim_validator/reasoning/prompts.py` and the signature and retry check in `src/claim_validator/reasoning/dspy_reasoner.py` (`extract_policy(text)`; segmentation problems returned to the model as feedback; the existing delimiter and data-block framing for the untrusted policy text)
- [X] T130 (Superseded by T133 to T139: segmentation was replaced by verified sections.) Store verified clauses and `keyword_flag` in `src/claim_validator/ingestion/extraction.py`, stop splitting at ingestion in `src/claim_validator/ingestion/service.py` (store first with no clauses), raise `SegmentationError` in `src/claim_validator/reasoning/base.py`, and expose `label`, `segmentation_note` and `extraction_error` in `src/claim_validator/api/responses.py` and contracts/openapi.yaml
- [X] T131 [P] (Superseded by T133 to T139: segmentation was replaced by verified sections.) Add `tests/scripted_segmenter.py` (a scripted model answer used only by tests), adapt the existing test factories, fakes, scripts and affected tests, and add `tests/unit/test_no_code_segmentation.py` asserting that no clause splitter exists in the product code
- [X] T132 Update the constitution (v2.2.0), spec (FR-002, FR-033, edge case, scenario, entity), research R4, R5 and R9, data-model, plan, quickstart and README, then run `ruff format --check .`, `ruff check .`, `mypy src ui scripts` and the offline suite

---

## Phase 13: Verified policy sections, select/judge pipeline and real-sample sets (FR-033, FR-034)

**Goal**: The extraction model copies fixed sections of the policy and claim; code verifies every value; validation is one clause-selection call and one judgement call, with money computed in code. Nothing here has a clause-review stage, agent, read-only tools or review budgets.

**Independent Test**: `tests/unit/test_policy_sections.py`, `tests/unit/test_claim_sections.py`, `tests/unit/test_deductible_waiver.py`, `tests/integration/test_policy_extraction_flow.py`; default offline suite (573 tests); opt-in `tests/anthropic/test_real_flow.py`.

- [X] T133 [P] Define `PolicyExtraction` (identification, policyholder, insured_risk, financial_terms, coverage, exclusions, special_conditions, extraction_notes) and `ClaimExtraction` (identification, incident, narrative, damage, claimant_statement) in `src/claim_validator/schemas.py`, with `Policy.extraction_note`, `Policy.extraction_version` (`CURRENT_EXTRACTION_VERSION = 1`) and `Clause.effect` in `src/claim_validator/models.py`
- [X] T134 [P] Verify sections in `src/claim_validator/verification/policy_sections.py`: values verbatim (whitespace-only differences tolerated, the stored value is the policy's own slice), unverifiable header values dropped into `dropped_fields`, unverifiable or missing coverage/exclusion/condition text sent back to the model, then `ExtractionVerificationError` and `extraction failed:` (tests in `tests/unit/test_policy_sections.py`)
- [X] T135 Build clauses from the sections in `src/claim_validator/ingestion/extraction.py` (`coverage`, `deductible`, exclusions, special conditions with `effect`), re-extract a `ready` policy without `extraction_version`, and rewrite `EXTRACT_POLICY_INSTRUCTIONS` in `src/claim_validator/reasoning/prompts.py` (tests in `tests/integration/test_policy_extraction_flow.py`)
- [X] T136 [P] Claim extraction in `src/claim_validator/ingestion/extraction.py` and `claim_amount.py`: verbatim-or-dropped values, code-parsed dates and money (claimed amount order: submitted, labelled field, single currency figure, model amount only to fill a gap or flag a conflict; code-parsed item lines win), claimant statement stored but never evidence (tests in `tests/unit/test_claim_sections.py`)
- [X] T137 Implement `select_clauses` (one decision-client call returning `ClauseSelection {clause_ids, notes}`; unknown ids are an invalid answer) and `judge` (one call, `DECIDE_INSTRUCTIONS`, over only the selected clauses and the claim facts) in `src/claim_validator/reasoning/dspy_reasoner.py`, and the fixed sequence in `src/claim_validator/pipeline.py`
- [X] T138 Removed: the clause-review stage, ReAct agent, read-only tools and review budgets (`ClauseReview`, `VerifiedClauseReview`, `review_tools`, `ensure_must_include` deleted); the model never states or computes money
- [X] T139 [P] Decision rules in `src/claim_validator/decision.py`: first-class UNCERTAIN, a multi-part condition with one part clearly not met is `not_satisfied`, `waives_deductible` conditions never gate coverage, deductible from the named or the policy's `deductible` clause, satisfied waiver gives deductible 0 and payable = claimed, unconfirmed waiver keeps the full deductible with the documented note, PARTIAL needs excluded items, a single-amount limit or a proportion (tests in `tests/unit/test_deductible_waiver.py`, `tests/unit/test_decision.py`)
- [X] T140 `claim-reset` counts rows with SQL so old-format data can still be counted and removed (`tests/unit/test_reset_cli.py`)
- [X] T141 [P] Opt-in real-API tests in `tests/anthropic/test_real_flow.py` for the sample motor policy (`tests/fixtures/policy_car.txt`) with `claim_track_day.txt` (UNCERTAIN, Article 5.2), `claim_dui_barrier.txt` (NOT_COVERED, Article 5.3) and `claim_rear_end.txt` (COVERED, waiver → deductible 0)
- [X] T142 [P] Separate real-sample eval set `evals/car/` (3 cases), run with `claim-eval --cases evals/car/cases --policies evals/car/policies`; the constitution (v5.0.0) allows it, clearly labelled and outside the default invented set
- [X] T143 Update spec (FR-002, FR-011, FR-025, FR-027, FR-033, FR-034), research R4, R5, R9, R11, R13, R16, data-model, plan, quickstart, contracts (`extraction_note` replaces `segmentation_note`) and README; the default offline suite (573 tests) passes with `ruff format --check .`, `ruff check .` and `mypy src ui scripts`

---

## Dependencies & Execution Order

- Setup (1) then Foundational (2), then user stories, then Polish (9).
- The foundational harness (T014) accepts any reasoner, so it does not depend on T033.
- US1 builds the whole pipeline spine, including extraction; US2, US3 and US4 extend
  `decision.py`, `pipeline.py`, `money.py` and `dspy_reasoner.py`, so run US1, US2, US3 in order, then
  US4 and US5 in either order; US6 needs US1 and benefits from the rest.
- Within a story: failing tests first, then parsers and models, then services, then routes.

### Parallel Opportunities

- Setup: T002, T004. Foundational: T006, T007, T008, T010, T011, T013, T015 together.
- US1: tests T016 to T022 and T024 together; implementation T025 to T032 and T036, T037 together; start T033 (DSPy spike) early.
- US2: tests T042 to T047 together; T054 alone.
- US4: tests T066 to T069 together; T073, T074, T077, T078 together.
- US6: T084 to T091 largely together.

### Parallel Example: User Story 1

```text
Task: "Unit tests for clause sectioning in tests/unit/test_sectioning.py"
Task: "Unit tests for code normalization in tests/unit/test_normalize.py"
Task: "Unit tests for the verbatim-or-dropped filter in tests/unit/test_extraction_filter.py"
Task: "Date and period normalization in src/claim_validator/ingestion/normalize.py"
```

## Implementation Strategy

### MVP First

1. Phases 1 and 2. 2. Phase 3 (US1) then STOP and validate offline with the quickstart steps 1 to
   3. The DSPy spike (T033) is inside US1 so the riskiest assumption is tested early.

### Incremental Delivery

US2 and US3 complete the three required scenarios and the exclusion guarantee, including the
oversized-policy UNCERTAIN rule; US4 adds hardening, lifecycle and eligibility; US5 the injection layers; US6 the CLIs and
evaluation; then Polish.

## Notes

- Commits require your explicit approval each time (global rule); task completion does not imply a commit.
- Every task keeps `ruff format`, `ruff check` and `mypy src` clean as it lands.
- No task may embed real assignment documents; all fixtures are invented.
