---
description: "Task list for opt-in local document debug logging"
---

# Tasks: Local Document Debug Logging

**Input**: `specs/002-document-debug-logging/spec.md`, `plan.md`, `research.md`, `data-model.md`, `contracts/document-debug-events.md`, and `quickstart.md`

**Tests**: Required by the specification. Write tests first, run them to observe failure, then implement and rerun. During implementation, new diagnostic coverage was consolidated in `tests/unit/test_document_debug.py`, `tests/unit/test_document_debug_reasoner.py`, and `tests/integration/test_document_debug.py` rather than expanding existing test files.

**Organization**: Shared switch and lifecycle support precede three independently verifiable user stories. Follow the event contract and the field definitions referenced below. Do not stage or commit without the user's explicit permission. Do not spawn agents unless the user explicitly requests delegation.

## Phase 1: Setup

- [x] T001 Review existing changes and relevant code without overwriting user work: `src/claim_validator/config.py`, `src/claim_validator/logging_setup.py`, `src/claim_validator/ingestion/service.py`, `src/claim_validator/reasoning/dspy_reasoner.py`, `src/claim_validator/verification/policy_sections.py`, and `tests/integration/test_extraction_lifecycle.py`.

## Phase 2: Foundational — Safe Diagnostic Context and Storage Boundaries

**Purpose**: Provide the switch and shared correlated events used by every story. No user-story implementation before this phase passes.

### Tests — write and observe failures first

- [x] T002 Add tests in `tests/unit/test_config.py` for unset, valid case-insensitive true/false values and invalid `CLAIM_DEBUG_DOCUMENTS` values; assert default false and errors do not echo the invalid value.
- [x] T003 Add tests in `tests/unit/test_logging_setup.py` for disabled silence, enabled event correlation, ordinary logs remaining independent, context reset after exceptions, isolated contexts, and a failing diagnostic handler not changing service outcomes; assert `DocumentDiagnostic.event`, `DocumentDiagnostic.entity`, and `DocumentDiagnostic.document_id` against `data-model.md`.
- [x] T004 Add tests in `tests/unit/test_ingestion_service.py` for `document_submitted` and `document_stored` emitted only after successful insert/update, pending and failed states, no false success on repository failures, safe exception handling, and no document content when disabled; assert `DocumentDiagnostic.status` and `DocumentDiagnostic.data` against `data-model.md` and `contracts/document-debug-events.md`.
- [x] T005 Run `.venv/bin/python -m pytest tests/unit/test_config.py tests/unit/test_logging_setup.py tests/unit/test_ingestion_service.py -q` and confirm new tests fail for missing behavior.

### Implementation

- [x] T006 Add `Settings.debug_documents: bool = False` and safe `CLAIM_DEBUG_DOCUMENTS` parsing to `src/claim_validator/config.py` according to `plan.md`; do not log environment values or configuration secrets.
- [x] T007 Implement opt-in `document_debug_context(enabled: bool, entity: str, document_id: str)` and `document_debug_event(event: str, **fields: object) -> None` in `src/claim_validator/logging_setup.py`, enforcing `DocumentDiagnostic.event`, `DocumentDiagnostic.entity`, and `DocumentDiagnostic.document_id` from `data-model.md`; contain diagnostic failures without including raw exception content.
- [x] T008 Add default-off keyword-only `debug_documents` to `IngestionService` in `src/claim_validator/ingestion/service.py`, scope each attempt with the helper, and emit submitted/stored/status events at correct write boundaries; enforce `DocumentDiagnostic.status` and `DocumentDiagnostic.data` from `data-model.md` and the event contract.
- [x] T009 Pass the setting through `src/claim_validator/api/app.py` and `src/claim_validator/cli/extract.py`; configure existing structured stderr logging for the CLI only when diagnostics are enabled, preserving existing API, CLI and repository behavior.
- [x] T010 Run `.venv/bin/python -m pytest tests/unit/test_config.py tests/unit/test_logging_setup.py tests/unit/test_ingestion_service.py tests/unit/test_extract_cli.py -q` and confirm all tests pass.

**Checkpoint**: Default-safe, per-document diagnostics are available through both application entry points without modifying extraction outcomes.

## Phase 3: User Story 1 — Diagnose Policy Extraction (Priority: P1)

**Goal**: See submitted policy text, the proposed sectioned extraction and the stored clauses, including rejected model attempts.

**Independent Test**: With a synthetic policy whose first model attempt has an unverifiable value and diagnostics enabled, identify the document, both attempts, and the saved policy; with diagnostics off no content is emitted.

### Tests — write and observe failures first

- [x] T011 [US1] Removed. (Gap-analysis tests for the old segmentation diagnostics; `PolicyGapAnalysis` no longer exists.)
- [x] T012 [US1] Add tests in `tests/unit/test_reasoner_logging.py` for enabled policy attempt diagnostics before verifier rejection, retry attempt numbers and document ID, proposed sectioned extraction, plus disabled-mode silence; assert `DocumentDiagnostic.attempt` and `DocumentDiagnostic.data` from `data-model.md` and `extraction_proposed` from `contracts/document-debug-events.md`.
- [x] T013 [US1] Add a synthetic integration case in `tests/integration/test_extraction_lifecycle.py` verifying policy submission, returned extraction, ready stored data, and unchanged extraction/API behavior with diagnostics enabled and disabled.
- [x] T014 [US1] Run `.venv/bin/python -m pytest tests/unit/test_reasoner_logging.py tests/integration/test_extraction_lifecycle.py -q` and confirm new tests fail.

### Implementation

- [x] T015 [US1] Removed. (`describe_segmentation` gap analysis was deleted with the old segmentation; proposed payloads are now the sectioned extraction dumps.)
- [x] T016 [US1] Instrument structured policy attempts before the existing check in `src/claim_validator/reasoning/dspy_reasoner.py`, emitting `extraction_proposed` per `contracts/document-debug-events.md`; do not expose provider messages or alter retries.
- [x] T017 [US1] Emit returned policy extraction data in `src/claim_validator/ingestion/service.py` via `extraction_returned` per `contracts/document-debug-events.md`, distinct from stored values and supported for injected reasoners.
- [x] T018 [US1] Run `.venv/bin/python -m pytest tests/unit/test_reasoner_logging.py tests/integration/test_extraction_lifecycle.py -q` and confirm all pass.

## Phase 4: User Story 2 — Trace Claim Submission (Priority: P1)

**Goal**: Trace claim text, model output, verified fields and the actual written representation.

**Independent Test**: Submit a synthetic claim with an invented model field that is dropped, then compare the proposed result with the verified stored result by claim ID.

### Tests — write and observe failures first

- [x] T019 [US2] Add tests in `tests/unit/test_reasoner_logging.py` for structured claim extraction attempts, attempt number and correlation, malformed/unavailable cases, and absence of claim values in disabled mode; assert `DocumentDiagnostic.attempt` and `DocumentDiagnostic.data` from `data-model.md`.
- [x] T020 [US2] Add synthetic lifecycle tests in `tests/integration/test_extraction_lifecycle.py` for claim submission, model-proposed versus dropped/verified fields, pending/unavailable and failed extraction, successful storage and retry, asserting `DocumentDiagnostic.status` and `DocumentDiagnostic.data` from `data-model.md` and the event contract.
- [x] T021 [US2] Run `.venv/bin/python -m pytest tests/unit/test_reasoner_logging.py tests/integration/test_extraction_lifecycle.py -q` and confirm new tests fail.

### Implementation

- [x] T022 [US2] Instrument structured claim extraction attempts before returning from `src/claim_validator/reasoning/dspy_reasoner.py`, preserving model errors and retries and emitting `extraction_proposed` per `contracts/document-debug-events.md`.
- [x] T023 [US2] Emit returned claim extraction data in `src/claim_validator/ingestion/service.py` with `extraction_returned` per `contracts/document-debug-events.md`, leaving verified and stored values separate.
- [x] T024 [US2] Run `.venv/bin/python -m pytest tests/unit/test_reasoner_logging.py tests/integration/test_extraction_lifecycle.py -q` and confirm all pass.

## Phase 5: User Story 3 — Control Sensitive Diagnostics (Priority: P1)

**Goal**: Confirm the switch can be turned on or off without changing normal logs or leaking sensitive contents by default.

**Independent Test**: Submit separate synthetic policy/claim inputs using unset, false and true settings; compare captured logs and confirm ordinary operational logging remains available.

### Tests — write and observe failures first

- [x] T025 [US3] Add end-to-end privacy tests in `tests/integration/test_extraction_lifecycle.py` for disabled/unset and enabled modes, separate app instances, retries and model errors; assert synthetic source text, proposed values and stored fields appear only in enabled diagnostic events.
- [x] T026 [US3] Add CLI tests in `tests/unit/test_extract_cli.py` for the switch, local stderr diagnostics, and unchanged user-facing retry behavior; include a follow-up run with the switch disabled.
- [x] T027 [US3] Run `.venv/bin/python -m pytest tests/integration/test_extraction_lifecycle.py tests/unit/test_extract_cli.py -q` and confirm any added requirements fail before implementation or are already demonstrably covered by the foundation.

### Implementation

- [x] T028 [US3] Complete any missing isolation or disabled-mode protections identified by T025–T027 in `src/claim_validator/logging_setup.py`, `src/claim_validator/ingestion/service.py`, `src/claim_validator/api/app.py`, and `src/claim_validator/cli/extract.py`; keep behavior consistent with `contracts/document-debug-events.md`.
- [x] T029 [US3] Run `.venv/bin/python -m pytest tests/integration/test_extraction_lifecycle.py tests/unit/test_extract_cli.py -q` and confirm all pass.

## Phase 6: Documentation and Verification

- [x] T034 Emit validation-scoped events from `src/claim_validator/pipeline.py` (`validation_started`, `policy_clauses`, `eligibility_decided`, `code_condition_verdicts`, `clauses_selected`, `reasoner_input`, `judge_returned`, `element_check_applied`, `reasoning_failed`, `injection_signals`, `validation_returned`) per `contracts/document-debug-events.md`, with `Pipeline(debug_documents=...)`.
- [x] T030 Document `CLAIM_DEBUG_DOCUMENTS=true`, disabling and restarting, service/CLI stderr, sensitive retention and document-provided secrets, and observability-only limitations in `README.md` and `.env.example`.
- [ ] T031 Run `.venv/bin/ruff format --check src tests ui`, `.venv/bin/ruff check src tests ui`, and `.venv/bin/mypy`; address any issues introduced by this work while preserving pre-existing changes. **Result:** lint and mypy pass; format check is blocked by pre-existing formatting in unchanged `ui/app.py`.
- [x] T032 Run `.venv/bin/python -m pytest` and report all failures and skipped real-provider tests accurately; verify the synthetic scenarios in `specs/002-document-debug-logging/quickstart.md`.
- [x] T033 Review the final unstaged diff and task statuses in `specs/002-document-debug-logging/tasks.md`; do not stage or commit without explicit permission.

## Dependencies & Execution Order

- T001 precedes the foundation; T002–T005 precede T006–T010.
- US1, US2 and US3 depend on the foundation. US1 and US2 both modify `src/claim_validator/reasoning/dspy_reasoner.py`, `src/claim_validator/ingestion/service.py`, and shared tests, so implement them sequentially in this workspace; US3 validates both.
- In each story, tests precede implementation, followed by its independent verification. Documentation and full verification follow all stories.
- Work on configuration tests in `tests/unit/test_config.py` can be performed independently once the relevant prerequisites are understood, but this plan does not authorize agent delegation.

## Implementation Strategy

The MVP is the shared safe context plus US1 policy diagnostics, demonstrated with a synthetic rejected extraction attempt. Then add claim tracing and full switch/privacy verification. The toggle is observability only: it does not repair extraction or automatically re-extract previously stored documents.
