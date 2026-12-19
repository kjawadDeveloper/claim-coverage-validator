# Local Document Debug Logging Implementation Plan

> **For the implementer:** Follow the project's Spec Kit tasks and implementation workflow; implement test-first in this session unless the user explicitly requests delegation.

**Goal:** Add independently switchable, sensitive local diagnostics for policy and claim extraction, and validation, without changing their behavior.

**Architecture:** A settings-controlled, off-by-default diagnostic helper emits structured events with explicit document and stage context. Ingestion logs submitted, proposed and successfully persisted values; model extraction attempts log the proposed sectioned extraction with per-request context, and validation logs its stage inputs and outputs. All sensitive output remains behind the switch, and diagnostic failures must not alter business behavior.

**Tech Stack:** Python 3.12, standard-library logging and contextvars, existing Pydantic models and pytest; no new dependencies.

**Branch**: `main` (the setup script reports the feature directory name, not the actual Git branch) | **Date**: 2026-12-18 | **Spec**: [spec.md](./spec.md)

## Global Constraints

- Default off; normal operational logs remain independent. Debug logs are sensitive, may include document-supplied secrets, and are intended only for controlled local use.
- Do not intentionally log application credentials or provider settings. Never log request headers, model prompts, client objects, raw exceptions, or environment contents.
- Diagnostic work must not alter model answers, extraction verification, retry behavior, storage semantics, API responses, or decisions. It must not change which text is stored as clauses.
- No new dependencies; tests use synthetic documents and run offline. Respect existing user changes and do not stage or commit without permission.

## Constitution Check

**Before research / after design: PASS.** Existing sectioned extraction and source verification remain unchanged (III, IX); model and storage interfaces remain separate (IV, IX); local structured logging never intentionally includes credentials (IV, VIII); tests use synthetic fixtures and scripted models (V, VI); no new runtime dependency or public API (VIII, IX); format, lint, type-check and offline tests remain quality gates (XI). Explicit document-content logging is an opt-in exception to the existing safe logging convention, not an exception to the constitution's prohibition on secret logging: source documents can themselves contain secrets, which must be disclosed to operators.

## Technical Context

- **Language/version**: Python 3.12; FastAPI application and optional local extraction CLI.
- **Storage**: existing SQLite repository; no schema or persistence changes.
- **Testing**: `.venv/bin/python -m pytest`, Ruff and mypy; scripted model responses, real app and repository for integration coverage.
- **Target**: local service and local extraction CLI; environment variable configured before process startup.
- **Constraints**: existing API unchanged; bounded extra work only when enabled; no network calls or new dependencies.
- **Scope**: policy and claim ingestion plus extraction retries, validation stage events but not changes to validation decisions or existing stored records.

## Project Structure

- Modify `src/claim_validator/config.py`: parse `CLAIM_DEBUG_DOCUMENTS` into a default-false setting; accept case-insensitive `1/true/yes/on` and `0/false/no/off` plus unset; reject invalid values without echoing their contents.
- Modify `src/claim_validator/logging_setup.py`: opt-in diagnostic context/event helpers, context-local document correlation and safe emission. Do not configure or log credentials.
- Modify `src/claim_validator/ingestion/service.py`: lifecycle events around existing saves, extraction and updates; pass explicit context for each document attempt.
- Modify `src/claim_validator/reasoning/dspy_reasoner.py`: instrument each structured extraction attempt before verification (`extraction_proposed`); no raw messages or model prompts.
- Modify `src/claim_validator/pipeline.py`: validation-scoped events (`validation_started`, `policy_clauses`, `clauses_selected`, `reasoner_input`, `judge_returned`, `validation_returned` and the others in the contract).
- Modify `src/claim_validator/api/app.py`, `src/claim_validator/cli/extract.py`: pass the setting to the ingestion service; configure logging for enabled CLI use.
- Modify `README.md` and `.env.example`: document off-by-default toggle, startup usage, output location, sensitive-data risk and behavior limitations.
- Add or update tests in `tests/unit/test_config.py`, `tests/unit/test_logging_setup.py`, `tests/unit/test_reasoner_logging.py`, `tests/unit/test_ingestion_service.py`, `tests/unit/test_extract_cli.py`, and `tests/integration/test_extraction_lifecycle.py` as appropriate.

## Interface Decisions

- `Settings.debug_documents: bool = False`; `Settings.from_env` reads `CLAIM_DEBUG_DOCUMENTS`.
- Add keyword-only `debug_documents: bool = False` to `IngestionService.__init__` after its existing positional arguments so existing callers retain behavior. App and CLI pass `settings.debug_documents` explicitly.
- Use context-local `(enabled, entity, document_id)` scope around each reasoner extraction; reset its token in `finally` so threads, concurrent requests, later jobs and exceptions cannot inherit a different document's state. CLI and API share the same service behavior.
- Emit sensitive events through an opt-in helper at the existing INFO logging level, independent of debug log level. Event fields are defined in [contracts/document-debug-events.md](contracts/document-debug-events.md). Do not compute or serialize sensitive payloads when disabled.
- Log a `document_submitted` event only after the pending insert succeeds; log `document_stored` only after a corresponding successful insert or update. Log a non-content failure status when an attempt fails or the model is unavailable. Do not catch or suppress original repository/model exceptions.
- For DSPy extraction attempts, emit `extraction_proposed` before the existing check, including the attempt number and structured output, so rejected attempts remain visible. At the service boundary, emit a separately named `extraction_returned` for returned data so injected reasoners remain observable too.
- `extraction_proposed` and `extraction_returned` carry the sectioned `PolicyExtraction`/`ClaimExtraction` dump. (Superseded: the former `describe_segmentation` gap analysis was removed together with whole-policy segmentation.) Compute payloads only with an enabled diagnostic context.
- `Pipeline(..., debug_documents=False)` opens a `validation` context keyed by claim ID and emits the validation events in the contract; there are no clause-review events.
- For stored events serialize the `Policy`/`Claim` object passed to the successful repository write with `model_dump(mode="json")`, redacting any nonempty `extraction_error` to avoid logging provider errors or secrets. This is the written representation, not an extra database read. Record state as `pending`, `ready` or `failed`, not as an assertion of external durability beyond the repository write.
- Diagnostic helper failures are contained without exposing exception content, so they cannot prevent or alter ingestion; successful storage events occur strictly after successful writes.

## Review Focus

- An invalid boolean value must not enable logs or echo sensitive configuration; add configuration tests.
- A document containing synthetic personal data must not appear in logs by default, including errors and model failures; test full lifecycle with captured records.
- A rejected first attempt followed by a corrected one must show both attempts with their numbers; test proposed values per attempt.
- Concurrent or subsequent attempts must never inherit another document's ID or enabled setting; test context reset after exceptions and context isolation.
- A failed insert/update or diagnostic logging exception must not claim storage success or change the original service outcome; test both against controlled repositories/handlers.

## Test-First Implementation Units

### Unit 1: Safe switch and diagnostic scope

**Files:** `src/claim_validator/config.py`, `src/claim_validator/logging_setup.py`, `tests/unit/test_config.py`, `tests/unit/test_logging_setup.py`.

**Interfaces:** Produces `Settings.debug_documents`, `document_debug_context(enabled: bool, entity: str, document_id: str)` and `document_debug_event(event: str, **fields: object) -> None`, with context reset and disabled short-circuiting. The event helper includes `entity` and `document_id` from the active context and does not change standard `log_event`.

- [ ] Write tests for unset, true/false variants, invalid values without value echo, disabled silence, enabled fields, exception-safe context cleanup and independent concurrent contexts.
- [ ] Run `.venv/bin/python -m pytest tests/unit/test_config.py tests/unit/test_logging_setup.py -q` and confirm new tests fail for missing behavior.
- [ ] Implement the minimal setting and context-scoped safe event helper.
- [ ] Run the same command and confirm all tests pass.

### Unit 2: Extraction attempts

**Files:** `src/claim_validator/reasoning/dspy_reasoner.py`, `tests/unit/test_reasoner_logging.py`.

**Interfaces:** Consumes Unit 1 diagnostic context. Emits attempt events conforming to the event contract. The existing policy extraction signature and acceptance checks do not change.

- [ ] Write tests for a rejected first model attempt followed by a successful attempt, for policy and claim; assert document ID, attempt number and proposed sectioned data; assert no diagnostics when disabled.
- [ ] Run `.venv/bin/python -m pytest tests/unit/test_reasoner_logging.py -q` and confirm new tests fail.
- [ ] Instrument structured extraction attempts before the existing check, for policy and claim attempts. Do not instrument raw provider messages or alter verification.
- [ ] Re-run the same tests and confirm they pass.

### Unit 3: Submission, storage and failure trace

**Files:** `src/claim_validator/ingestion/service.py`, `src/claim_validator/api/app.py`, `src/claim_validator/cli/extract.py`, `tests/unit/test_ingestion_service.py`, `tests/unit/test_extract_cli.py`, `tests/integration/test_extraction_lifecycle.py`.

**Interfaces:** Consumes Units 1–2 and the existing `Repository`/`CoverageReasoner` interfaces. `IngestionService(..., *, debug_documents: bool = False)` provides scoped diagnostics with contract-defined lifecycle events; API and CLI inject the setting.

- [ ] Write synthetic tests for policy and claim submission, model-proposed versus verified/dropped fields, successful pending and ready writes, pending/unavailable and failed extraction, failed insert/update without false stored events, and retries with the same document ID. Check captured logs with switch off and on and assert API/storage behavior is unchanged.
- [ ] Run `.venv/bin/python -m pytest tests/unit/test_ingestion_service.py tests/unit/test_extract_cli.py tests/integration/test_extraction_lifecycle.py -q` and confirm new tests fail.
- [ ] Implement service-scoped events, pass the switch through app and CLI, and configure the CLI's existing structured logging when diagnostics are enabled. Preserve existing exception behavior and do not log exception messages.
- [ ] Run the same tests and confirm they pass.

### Unit 4: Documentation and full verification

**Files:** `README.md`, `.env.example`, feature documentation.

- [ ] Document `CLAIM_DEBUG_DOCUMENTS=true`, how to disable it, service and CLI stderr output, persistence risk, example using synthetic data, and the fact that logging does not fix or retroactively re-extract documents.
- [ ] Run `.venv/bin/ruff format --check src tests ui`, `.venv/bin/ruff check src tests ui`, `.venv/bin/mypy`, and `.venv/bin/python -m pytest`; report any failures or skips accurately.
- [ ] Review the Git diff, including pre-existing staged changes, without staging, reverting or committing anything.

## Complexity Tracking

No constitution violations or new dependencies. Context-local correlation is necessary to associate concurrent model retries with the correct document without modifying the public reasoner protocol.
