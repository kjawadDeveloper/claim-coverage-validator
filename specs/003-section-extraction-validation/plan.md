# Implementation Plan: Sectioned Extraction and Select-then-Judge Validation

**Branch**: `003-section-extraction-validation` (Spec Kit feature identifier; checkout remains `main`) | **Date**: 2026-12-19 | **Spec**: [spec.md](./spec.md)

> **Superseded note:** The first plan for this feature described a bounded read-only clause-review
> agent. That agent was removed. This plan describes what is built: fixed-section extraction and
> select-then-judge validation. No commit, push, merge, or paid provider call is authorized by
> this plan; obtain explicit approval first.

## Summary

Replace whole-policy segmentation with fixed sections that the model copies and code verifies
against the unchanged text. Validate by code-only eligibility, then one clause-selection call and
one judgment call over only the selected clauses, then code verification and code-computed money.
UNCERTAIN is first-class, a deductible waiver never gates coverage, `POST /validate` is preserved,
and a separate real-sample eval set sits outside the invented default set.

## Technical Context

**Language/Version**: Python 3.12 (`>=3.12,<3.13`), `uv`, project-local `.venv`.

**Primary Dependencies**: Existing FastAPI, Pydantic, DSPy (locked), uvicorn, pypdf; no new
runtime dependency. DSPy remains imported only in `reasoning/dspy_reasoner.py`.

**Storage**: Existing SQLite repository stores policy/claim models as JSON. A policy stores its
header fields, `extraction_note`, `extraction_version` (`CURRENT_EXTRACTION_VERSION = 1`) and its
clauses. A READY policy without the current version is re-extracted. `claim-reset` counts rows
with SQL so old-format data can still be counted and removed.

**Testing**: pytest; the default offline suite (566 tests, 5 real-API tests skipped) uses scripted model clients, real
HTTP/SQLite/pipeline and invented data. `tests/anthropic/test_real_flow.py` holds opt-in real-API
tests for the sample motor policy (`tests/fixtures/policy_car.txt`). Scripted tests check
application behaviour, not model quality.

**Model evaluation**: `claim-eval` uses the real pipeline and an actual configured model. A
potentially paid hosted run is started by a human and prompts for `yes` before any paid call;
missing, declined or non-interactive confirmation aborts. AI coding agents MUST NOT start paid
evaluations. `evals/car/` (4 cases) is a separate real-sample set run with
`claim-eval --cases evals/car/cases --policies evals/car/policies`.

**Target Platform**: macOS/Linux local development, the existing REST deployment, and a Docker/Compose run path for reviewers (`docker compose up --build`).

**Project Type**: Existing Python backend REST service with local CLI/evaluation and optional UI.

**Constraints**: Exactly the existing three public POST endpoints. Inputs are untrusted. The
configured provider client is the sole model network path. Two decision-model calls per
validation (select, judge); extraction calls are bounded by `MODEL_MAX_RETRIES` (default 2) and
transient provider retries separately. Existing input limits of 200,000 policy and 50,000 claim
characters are unchanged; text is never truncated, a request over the model context limit is UNCERTAIN.

**Scale/Scope**: One requested policy/claim pair per validation.

## Constitution Check

*Gate evaluated against constitution v6.2.0.*

| Principle | Gate | Design evidence |
|---|---|---|
| I, II: evidence and UNCERTAIN | PASS | Quotes verified against the policy; ambiguity, partial matches, missing corroboration, invalid answers, failed extraction and context limits give HTTP 200 UNCERTAIN with notes. |
| III: code enforces, model chooses | PASS | The model copies sections and selects and judges; code verifies each copied value, citations, ids, verdicts and computes money. |
| IV: swappable reasoning | PASS | DSPy confined to one module; extraction and decision use the provider-independent `ModelClient`. |
| V, VI, VII: tests and evaluation | PASS | Offline scripted tests; `claim-eval` on actual models with a paid-run gate; the labelled real-sample set (`evals/car/`, sample fixtures) is allowed by principles VI and VII as amended in 5.0.0. |
| VIII: dependencies, untrusted input | PASS | No new dependency; source text stays data. |
| IX: bounded judgment | PASS | Code loads the pair, checks eligibility, selects, judges once, then verifies and computes. No agent, no tools. |
| X: API and reset | PASS | Three public POST routes and CLI-only reset unchanged. |
| XI, XII: quality, docs | PASS | ruff (including `PLC0415`), mypy and the suite; answer classes describe their own fields (`design-answer-classes.md`); README describes the flow and the Docker run path (FR-019). |

**Honest limitation**: The coverage block is one clause, so a liability limit inside it is not
applied unless a limit clause states one amount. A claim with two heads (own damage and
third-party liability) is decided as one claim with one claimed amount. Verbatim checks prove a
value is in the document, not that the model chose the right section.

## Project Structure

### Documentation (this feature)

```text
specs/003-section-extraction-validation/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── design-answer-classes.md
├── contracts/validate.md
├── quickstart.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
src/claim_validator/
├── schemas.py                         # PolicyExtraction, ClaimExtraction, ClauseSelection, ReasonerOutput, CoverageDecision
├── models.py                          # Policy, Claim, Clause, CURRENT_EXTRACTION_VERSION
├── reasoning/base.py                  # extract_policy, extract_claim, select_clauses, judge; typed failures
├── reasoning/dspy_reasoner.py         # only DSPy import
├── reasoning/prompts.py               # EXTRACT_POLICY_INSTRUCTIONS, DECIDE_INSTRUCTIONS, data fencing
├── verification/policy_sections.py    # verbatim check of the fixed sections; builds the clauses
├── verification/{citations,conflicts,elements,exclusions,quotes,schema}.py
├── ingestion/extraction.py            # applies verified sections; ExtractionVerificationError
├── ingestion/service.py               # re-extract READY policies without the current version
├── eligibility/                       # code-only holder, period and deadline checks
├── selection/                         # all-clauses selector
├── pipeline.py                        # load, extract, eligibility, select, judge, verify
├── decision.py, money.py              # waiver scope, deductible and payable in code
├── cli/{evaluate,reset,extract}.py    # eval paid-call gate; SQL-counting reset
└── api/                               # unchanged public route/response contract

tests/unit/, tests/integration/        # scripted clients, invented data
tests/anthropic/test_real_flow.py      # opt-in real-API tests (sample motor policy)
tests/fixtures/                        # invented fixtures plus the labelled sample
evals/cases, evals/policies            # invented default set
evals/car/{cases,policies}             # labelled real-sample set (4 cases)
Dockerfile, docker-compose.yml, .dockerignore   # reviewer run path (FR-019)
scripts/run_evals.sh                   # runs claim-eval inside the running container
```

**Structure Decision**: Extend existing modules. The sections are checked by one verifier
(`verification/policy_sections.py`); validation keeps the fixed pipeline with two model calls.

## Design and Execution Outline

### 1. Fixed-section policy extraction

- **Files**: `schemas.py`, `reasoning/prompts.py`, `verification/policy_sections.py`,
  `ingestion/extraction.py`; tests in `tests/unit/test_policy_sections.py`,
  `tests/unit/test_extraction_filter.py`, `tests/integration/test_policy_extraction_flow.py`.
- **Behaviour**: `PolicyExtraction` carries identification, policyholder, insured_risk,
  financial_terms, coverage, exclusions, special_conditions and extraction_notes. Code locates
  each value in the unchanged text ignoring whitespace, stores the policy's own slice, drops
  unverifiable header values into `dropped_fields`, and returns a problem for unverifiable or
  missing coverage, exclusion or condition text. Problems go back to the model within the retry
  bound, then raise `ExtractionVerificationError` (`extraction failed: ...`).
- **Clauses**: `coverage`, `deductible`, exclusions and special conditions as in FR-004.

### 2. Claim extraction

- **Files**: `schemas.py` (`ClaimExtraction`), `ingestion/extraction.py`,
  `ingestion/claim_amount.py`, `ingestion/normalize.py`; tests in `tests/unit/test_claim_sections.py`
  and `tests/unit/test_claim_amount.py`.
- **Behaviour**: verbatim-or-dropped values, dates and money parsed by code, amount order and
  item rules as in FR-005; the claimant statement is stored but never used as evidence.

### 3. Re-extraction of old READY policies

- **Files**: `models.py`, `ingestion/service.py`; tests in `tests/unit/test_ingestion_service.py`,
  `tests/integration/test_extraction_lifecycle.py`.
- **Behaviour**: a READY policy without `extraction_version == CURRENT_EXTRACTION_VERSION` is
  re-extracted from its unchanged text; failed re-extraction never serves stale clauses.

### 4. Select-then-judge validation

- **Files**: `pipeline.py`, `reasoning/base.py`, `reasoning/dspy_reasoner.py`,
  `reasoning/prompts.py`, `selection/`; tests in `tests/integration/test_flow_*.py`,
  `tests/unit/test_dspy_reasoner.py`, `tests/unit/test_selection.py`.
- **Behaviour**: `select_clauses(policy, claim)` is one call on the decision client returning
  `ClauseSelection` from the stored clauses and extracted claim facts (full claim text only when a
  field was dropped; `render_selection_inputs`); unknown ids are an invalid answer. `judge(request)` is one call with
  `DECIDE_INSTRUCTIONS` over only the selected clauses plus the claim facts. Code applies the
  element check, verifies the answer and builds the decision. Invalid output and context limits
  become UNCERTAIN; provider outage is 503.

### 5. Decision rules, waiver and money

- **Files**: `decision.py`, `money.py`, `eligibility/deadlines.py`, `verification/*`; tests in
  `tests/unit/test_decision.py`, `tests/unit/test_deductible_waiver.py`,
  `tests/unit/test_money.py`, `tests/unit/test_conditions.py`,
  `tests/integration/test_eligibility_conditions.py`.
- **Behaviour**: UNCERTAIN first-class; a waiver condition never gates coverage; satisfied waiver
  gives deductible 0 and payable equal to claimed; unconfirmed waiver keeps the deductible and adds
  the note in FR-007; PARTIAL needs excluded items, a single-amount limit clause or a proportion.

### 6. Evaluation, real-sample set and tooling

- **Files**: `cli/evaluate.py`, `cli/reset.py`, `evals/car/`, `tests/anthropic/test_real_flow.py`;
  tests in `tests/unit/test_eval_runner.py`, `tests/unit/test_reset_cli.py`.
- **Behaviour**: paid-run gate with a typed `yes`; `claim-reset` counts rows in SQL; the sample set
  and opt-in real-API tests as in User Story 4.
- **Verification**: `env -u ANTHROPIC_API_KEY -u RUN_ANTHROPIC_TESTS uv run
  pytest`, `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src`. No paid
  provider test is run without separate explicit approval.

### 7. Answer classes describe themselves

- **Files**: `schemas.py` (`Strict`, `DescribedEnum`), `reasoning/schema_text.py`,
  `reasoning/dspy_reasoner.py` (`_ClassAdapter`), `reasoning/prompts.py`; test in
  `tests/unit/test_schema_text.py`; design in [design-answer-classes.md](./design-answer-classes.md).
- **Behaviour**: field meanings are attribute docstrings and enum values carry when to choose them;
  the prompt is generated from the classes and the instructions keep only the procedure.

### 8. Reviewer run path

- **Files**: `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `scripts/run_evals.sh`,
  `README.md` ("Run with Docker").
- **Behaviour**: FR-019: one command starts the API (:8000) and UI (:8501); the key comes from
  `.env` at run time and is never in the image; `scripts/run_evals.sh` runs `claim-eval` in the
  running container and keeps the typed-`yes` gate.
- **Verification**: `docker compose up --build`, `curl localhost:8000/openapi.json`, the UI shows
  its three tabs, and the script cancels without a terminal before any provider call.

## Review Focus

1. **Verbatim guarantee**: a stored value must be the policy's own slice; nothing the model
   reworded may be stored (unit 1).
2. **Stale extraction**: a READY policy without the current version must be re-extracted (unit 3).
3. **Selection integrity**: an unknown clause id must not reach the judgment (unit 4).
4. **Waiver vs coverage**: an unmet waiver alone does not deny coverage, but a failed coverage
   condition or exclusion still does (unit 5).
5. **Eval separation**: the real-sample set stays labelled and outside the invented default set
   (unit 6).
6. **No secrets in the image**: `.env` and credentials never enter the Docker image (unit 8).

## Complexity Tracking

No constitution violation. The earlier agent, its tools, budgets and per-clause review records
were removed; the remaining complexity is the verifier for the fixed sections and the two-call
validation.
