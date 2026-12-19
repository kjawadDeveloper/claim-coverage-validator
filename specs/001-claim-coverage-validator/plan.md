# Implementation Plan: Claim Coverage Validator

**Branch**: `001-claim-coverage-validator` | **Date**: 2026-12-17 | **Spec**: [spec.md](./spec.md)

## Summary

A REST service (`POST /policies`, `POST /claims`, `POST /validate`) that decides coverage with a
fixed pipeline. **Ingestion** converts any supported input to text (`DocumentReader`), validates
structure only, inserts a row with `extraction_status = pending`, then runs a DSPy extraction
(small model) that copies fixed sections of a policy (identification, policyholder, insured risk,
financial terms, coverage block, exclusions, special conditions) and of a claim (identification,
incident, narrative, damage, claimant statement). Every extracted value must appear verbatim in
the stored text or is dropped; dates and money are normalized in code. The row becomes `ready` or
`failed` (`extraction failed:` when policy text cannot be verified); if the model is down it stays
`pending` and is retried at validation or by the `claim-extract` CLI. **Validation** is a fixed
pipeline with no agent, no tools and no review stage: early 404, ensure both documents are
extracted, code eligibility checks (holder, period, deadlines), `select_clauses` (one decision-client call returning clause ids),
`judge` (one decision call over only the selected clauses and the claim facts), then verification,
code-computed money (deductible, waiver, payable) and the downgrade-to-UNCERTAIN rules. All earlier choices remain unless stated.

## Technical Context

**Language/Version**: Python 3.12, uv, project-local git-ignored `.venv`

**Runtime dependencies** (unchanged, each justified in README): `fastapi`, `uvicorn`, `pydantic`,
`dspy` (pinned, one module), `pypdf`. Date parsing, keyword scan and name matching are plain
Python.

**Dev dependencies**: `pytest`, `ruff`, `mypy`.

**Storage**: SQLite via stdlib (`CLAIM_DB_PATH`, default `./data/claims.db`): `policies`,
`claims`. Stores converted text only.

**Models (Anthropic Messages API)**:

| Variable | Default | Use |
|----------|---------|-----|
| `MODEL_MAX_RETRIES` | `2` | Bounded retries on invalid model output |
| `MODEL_TIMEOUT` | `300` | Per-request model timeout in seconds |
| `ANTHROPIC_API_KEY` | unset | API key for Anthropic; read from the environment only, never stored or logged |
| `ANTHROPIC_MODEL` | provider default | Fallback model for both roles |
| `ANTHROPIC_EXTRACT_MODEL` | `ANTHROPIC_MODEL` | Small, fast extraction model |
| `ANTHROPIC_DECISION_MODEL` | `ANTHROPIC_MODEL` | Stronger decision model |
| `MODEL_TRANSIENT_RETRIES` | `3` | Retries after a transient model failure (exponential backoff, research R23) |
| `MODEL_BACKOFF_BASE_SECONDS` | `0.5` | First backoff delay; doubles on each retry |
| `MODEL_BACKOFF_MAX_SECONDS` | `8` | Cap for a single backoff delay (full jitter applied) |

Final model defaults are confirmed by the evaluation harness (task: run both pairings).

**Testing**: pytest. Default suite runs the real app on an ephemeral port over `urllib`, real
SQLite, real pipeline; only the model clients are scripted fakes (one scripted client per role).
The real Anthropic suite is marked `anthropic`, enabled by `RUN_ANTHROPIC_TESTS=1`.

**Target Platform**: macOS/Linux developer machine with an Anthropic API key.

**Project Type**: Single backend web service plus three CLIs (`claim-reset`, `claim-extract`,
`claim-eval`).

**Performance Goals**: Interactive review; no numeric target (SC-010). Evaluation reports p50/p95
per stage (extraction, decision).

**Constraints**: Offline default tests; no secrets; model has no tools/network/files (no agent, no review budgets); temperature 0
and fixed seed; bounded retries; body limit 5 MB; text limits 200,000 (policy) and 50,000 (claim)
characters.

**Scale/Scope**: Single-user local service; policies from one page to a few hundred clauses.

## Constitution Check (v1.1.0)

*GATE: passes before Phase 0 and after Phase 1 design.*

| Principle | Status | How the design meets it |
|-----------|--------|-------------------------|
| I Evidence-grounded | PASS | Citations and eligibility evidence are substrings of the stored text; failures → UNCERTAIN |
| II UNCERTAIN first-class | PASS | Unclear eligibility, unknown conditions, conflicting endorsements, pending extraction results all handled; always 200 with notes |
| III Code enforces rules | PASS | Strict schemas; verbatim-or-dropped extraction; dates and money normalized only in code; bounded retries; 503 when model unreachable |
| IV Swappable reasoning | PASS | `CoverageReasoner` (extract_policy, extract_claim, select_clauses, judge); DSPy only in `reasoning/dspy_reasoner.py`; two models by env; ingestion never needs the model up |
| V Integration-first | PASS | Real HTTP/storage/pipeline; scripted model clients only |
| VI Synthetic fixtures | PASS | Default fixtures/eval cases invented; a clearly labelled real-sample set (`evals/car/`, `tests/anthropic/`) is allowed outside it (constitution 5.0.0) |
| VII Local evaluation | PASS | Adds extraction accuracy and inline-exception exclusion recall (SC-011) |
| VIII Minimal deps/untrusted input | PASS | No new package; extraction prompts also use per-request data blocks |
| IX Boundaries / fixed pipeline | PASS | `validate` is a function with fixed ordered stages; two single model calls (select, judge); no tool loop |
| X Local-only reset | PASS | `claim-reset` and `claim-extract` are CLIs only; API stays at three endpoints |
| XI Code quality | PASS | ruff/mypy gates |
| XII Simplicity/docs | PASS | README updated (models, retry, whole-policy context, decisions not taken: retrieval and re-ranker, background queue) |

No violations; Complexity Tracking not required. Departures from the previous plan, all driven by
spec FR-021 to FR-027: two model roles, extraction at ingestion, all stored clauses in context (no retrieval), eligibility checks, condition verdicts and conflict handling.

## Project Structure

### Documentation (this feature)

```text
specs/001-claim-coverage-validator/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── openapi.yaml
│   └── cli.md
└── tasks.md
```

### Source Code (repository root)

```text
pyproject.toml, uv.lock, README.md, .gitignore
src/claim_validator/
├── api/                 # app factory, routes, error mapping, body-size limit
├── config.py            # Settings (models, num_ctx, retries, db path)
├── models.py            # Pydantic models and enums
├── logging_setup.py
├── storage/             # sqlite3 repository
├── documents/           # DocumentReader + plain/markdown/docx/pdf readers
├── ingestion/
│   ├── validation.py    # structure-only checks
│   ├── service.py       # insert pending → extract → update status
│   ├── extraction.py    # verbatim filter, verified sections → clauses, status transitions, retry
│   ├── normalize.py     # date and period parsing (code only)
│   └── claim_amount.py  # amount determination
├── eligibility/         # holder match, period check, deadline conditions
├── selection/
│   ├── base.py          # ClauseSelector protocol, SelectionResult
│   ├── keyword_scan.py  # restriction keyword scan
│   ├── full_context.py  # AllClausesSelector, the only implementation
├── safety/              # per-request delimiter, data blocks, injection signals
├── reasoning/
│   ├── base.py          # CoverageReasoner, ModelClient protocols; errors
│   ├── backoff.py       # exponential backoff with jitter for transient failures (research R23)
│   ├── anthropic_client.py # stdlib Messages API client (research R24)
│   └── dspy_reasoner.py # ONLY module importing dspy
├── verification/        # schema, citations, verdict completeness, conflicts, element check, policy_sections (R5)
├── money.py
├── decision.py
├── pipeline.py          # fixed validate pipeline
├── cli/                 # reset.py, extract.py, evaluate.py
└── evaluation/
ui/                  # optional Streamlit interface (separate process, public API only; research R25)
evals/cases/{core,injection}/   # now include expected extraction and inline-exception cases
evals/car/ (separate 3-case eval set for the sample motor policy)
tests/{fixtures,integration,unit,anthropic}/ + scripted_model.py   # default suite: about 550 offline tests
```

**Structure Decision**: Single package, one module per component. Models stay swappable behind
`CoverageReasoner`; retrieval can be added later behind `ClauseSelector` (production path:
hybrid BM25 + embeddings with Reciprocal Rank Fusion, not built).

## Phase Artifacts

- Phase 0: [research.md](./research.md)
- Phase 1: [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)
- Tasks: [tasks.md](./tasks.md) (generated by `/speckit.tasks`).
