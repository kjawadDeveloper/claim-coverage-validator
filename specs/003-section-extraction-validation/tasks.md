---
description: "Dependency-ordered tasks for sectioned extraction and select-then-judge validation"
---

# Tasks: Sectioned Extraction and Select-then-Judge Validation

**Input**: `specs/003-section-extraction-validation/spec.md`, `plan.md`, `research.md`, `data-model.md`, `contracts/validate.md`, and `quickstart.md`.

**Superseded note**: This task list was first written for a clause-review agent (tools, budgets, per-clause review records, whole-policy segmentation). That work was removed and its tasks are dropped. The list below describes the feature as built and marks what exists in the code as done.

**Prerequisites**: Python 3.12; existing `uv.lock`; constitution v6.2.0. Preserve existing staged and unstaged work. Use only invented data in the default tests; the sample motor policy is a labelled real sample used only for the opt-in real-API tests and `evals/car/`.

**Tests**: Scripted model clients in the default suite (566 tests); no server or API key. Actual-model `claim-eval` is separate: potentially paid hosted evaluations require manual human initiation and a typed `yes`; AI coding agents MUST NOT start paid evaluations.

**Git**: No commit, push, merge, reset, or tag without explicit approval; before a commit, show the exact file list and message. Do not stage unrelated changes.

## Phase 1: Setup

- [X] T001 Run the default offline baseline (`uv run pytest`, `ruff format --check .`, `ruff check .`, `mypy src`) with provider keys and opt-in flags unset
- [X] T002 [P] Keep scripted model clients and helper builders in `tests/scripted_model.py` and `tests/scripts.py`, independent of DSPy and any real provider
- [X] T003 Superseded: the scripted ReAct compatibility test belongs to the removed agent; the leftover test and code are tracked in T053

## Phase 2: Foundational (fixed-section extraction)

### Tests first

- [X] T004 [P] Schema tests in `tests/unit/test_schemas.py` for `PolicyExtraction` and `ClaimExtraction` (strict fields, `effect` values, `extraction_notes` length, clause id length)
- [X] T005 [P] Section verification tests in `tests/unit/test_policy_sections.py`: verbatim and whitespace-tolerant values, dropped header values listed in `dropped_fields`, unverifiable or missing coverage/exclusion/condition text as a problem, own ids versus `E1`/`S1`, duplicate ids made unique
- [X] T006 [P] Persistence and lifecycle tests in `tests/unit/test_repository.py`, `tests/unit/test_ingestion_service.py` and `tests/integration/test_extraction_lifecycle.py`: a READY policy without the current `extraction_version` is re-extracted, failed re-extraction serves no stale clauses, current-version READY is not re-extracted
- [X] T007 [P] Claim extraction tests in `tests/unit/test_claim_sections.py` and `tests/unit/test_claim_amount.py`: verbatim-or-dropped values, code-parsed dates and money, amount order, code-parsed "Item - ..." lines win, claimant statement never evidence

### Implementation

- [X] T008 Implement `PolicyExtraction` and `ClaimExtraction` in `src/claim_validator/schemas.py` (data-model.md "Policy extraction", "Claim extraction")
- [X] T009 Update `EXTRACT_POLICY_INSTRUCTIONS` and the claim extraction prompt in `src/claim_validator/reasoning/prompts.py` to ask for fixed sections, not whole-policy segmentation
- [X] T010 Implement `check_policy_sections` and `SectionsResult` in `src/claim_validator/verification/policy_sections.py`; sections become the `coverage`, `deductible`, exclusion and condition clauses with `effect` and `must_include`
- [X] T011 Apply verified sections in `src/claim_validator/ingestion/extraction.py`; raise `ExtractionVerificationError("extraction failed: ...")` after the bounded retries and store no unverified clauses
- [X] T012 Add `extraction_note`, `extraction_version` (`CURRENT_EXTRACTION_VERSION = 1`) and the header fields to `Policy` in `src/claim_validator/models.py`; remove `segmentation_note`, `segmentation_version` and `non_clause_segments`
- [X] T013 Re-extract READY policies without the current version in `src/claim_validator/ingestion/service.py`
- [X] T014 Return `extraction_note` in the `POST /policies` response in `src/claim_validator/api/responses.py`; `clauses` items keep `clause_id`, `label`, `section`, `kind`, `text`
- [X] T015 Removed: clause review schema and verifier (`ClauseReview`, `VerifiedClauseReview`, `verify_clause_reviews`) and the 70% coverage and non-clause segment checks
- [X] T016 Make `claim-reset` count rows with SQL so old-format data can still be counted and removed (`src/claim_validator/cli/reset.py`, `tests/unit/test_reset_cli.py`)

**Checkpoint**: Only verified sections reach validation; old-format policies are re-extracted.

## Phase 3: User Story 2 — Select-then-judge validation with UNCERTAIN first (P1)

### Tests first

- [X] T017 [P] [US2] Flow tests in `tests/integration/test_flow_covered.py`, `test_flow_exclusion_partial.py` and `test_flow_uncertain.py`: one selection call, one judgment call over only the selected clauses, each decision class, UNCERTAIN on ambiguity
- [X] T018 [P] [US2] Selection tests in `tests/unit/test_selection.py` and an unknown-clause-id case in `tests/unit/test_dspy_reasoner.py`
- [X] T019 [P] [US2] Contract tests in `tests/integration/test_contract.py`: unchanged `POST /validate` fields for COVERED, NOT_COVERED, PARTIAL and UNCERTAIN; 404 before any model call; 503 on unavailable provider
- [X] T020 [P] [US2] Verification tests in `tests/unit/test_decision.py`, `test_downgrade.py`, `test_conflicts.py`, `test_citations.py`, `test_verdicts.py` for verbatim citations, known ids, complete verdicts, element check, conflicts and PARTIAL requirements

### Implementation

- [X] T021 [US2] Define `select_clauses(policy, claim) -> list[str]` and `judge(request) -> ReasonerOutput` in `src/claim_validator/reasoning/base.py`; implement both on the decision client in `src/claim_validator/reasoning/dspy_reasoner.py` with `ClauseSelection` and `DECIDE_INSTRUCTIONS`
- [X] T022 [US2] Implement the sequence load (404 first), ensure extraction, eligibility, select, judge, element check, verify in `src/claim_validator/pipeline.py`; invalid output and context limits become UNCERTAIN, provider outage stays 503
- [X] T023 [US2] Build the judgment input from only the selected clauses plus claim facts (incident type, third party, police report, alcohol/substances, narrative) in `build_reasoner_input`
- [X] T024 [US2] Apply UNCERTAIN-first rules in `src/claim_validator/decision.py`: ambiguous wording, partly matching criteria, missing corroboration; a multi-part condition with one part clearly not met is `not_satisfied`; PARTIAL needs excluded items, a single-amount limit clause or a covered proportion; deductible and payable only for COVERED and PARTIAL
- [X] T025 [US2] Removed: ReAct agent, read-only review tools, review budgets and limits, `ensure_must_include`

## Phase 4: User Story 3 — Deductible waiver does not gate coverage (P1)

### Tests first

- [X] T026 [P] [US3] Waiver tests in `tests/unit/test_conditions.py` and `tests/unit/test_deductible_waiver.py`: `waives_deductible` and target `deductible_waiver` never gate coverage; independent coverage conditions and exclusions still apply
- [X] T027 [P] [US3] Money tests in `tests/unit/test_money.py`: satisfied waiver gives deductible 0 and payable = claimed; unconfirmed waiver keeps the full deductible and adds the waiver note; the model-named deductible clause, else the policy `deductible` clause; money is computed in code
- [X] T028 [US3] End-to-end cases in `tests/integration/test_eligibility_conditions.py`

### Implementation

- [X] T029 [US3] Route condition verdicts by effect and target in `src/claim_validator/decision.py` and `src/claim_validator/eligibility/deadlines.py`
- [X] T030 [US3] Apply the waiver and deductible rules in `src/claim_validator/decision.py` and `src/claim_validator/money.py` (note: "Deductible waiver condition(s) <ids> were not shown to be met, so the full deductible applies.")

## Phase 5: User Story 4 — Real-sample evaluation set and offline tests (P2)

- [X] T031 [P] [US4] Confirm the default suite (566 tests) runs with scripted clients and no key or server
- [X] T032 [P] [US4] Opt-in real-API tests in `tests/anthropic/test_real_flow.py` for the sample motor policy (`tests/fixtures/policy_car.txt`): `claim_track_day.txt` UNCERTAIN (Article 5.2), `claim_dui_barrier.txt` NOT_COVERED (Article 5.3), `claim_rear_end.txt` COVERED with deductible 0 (waiver)
- [X] T033 [US4] Add the separate real-sample eval set `evals/car/` (`car_policy.txt`; a fourth, PARTIAL case was added in T055), run with `claim-eval --cases evals/car/cases --policies evals/car/policies`
- [X] T034 [US4] Amend the constitution to version 5.0.0 to allow a clearly labelled real-sample set outside the invented default set (principles VI and VII)
- [X] T035 [P] [US4] Paid-run gate tests in `tests/unit/test_eval_runner.py`: every run needs an interactive typed `yes` before any model is built; declined, absent, non-interactive and environment-variable attempts make zero paid calls
- [X] T036 [US4] Implement the gate in `src/claim_validator/cli/evaluate.py`; AI coding agents never start paid evaluations

## Phase 6: Polish & Cross-Cutting

- [X] T037 [P] Update `README.md` for the sectioned extraction, select-then-judge flow, `extraction_note`, the car eval set and the paid-run gate
- [X] T038 [P] Audit fixtures: the sample text appears only in `tests/fixtures/{policy_car,claim_rear_end,claim_dui_barrier,claim_track_day}` and `evals/car/` (cases tagged `real`); the default set (`evals/cases`, `evals/policies`) is invented; removed three unused leftovers (`tests/fixtures/policy_large.md`, `tests/fixtures/policy_unstructured.txt`, `evals/policies/large.md`)
- [X] T039 Verified: the only routes are `POST /policies`, `/claims` and `/validate`; runtime dependencies are dspy, fastapi, pydantic, pypdf and uvicorn; DSPy is imported only in `src/claim_validator/reasoning/dspy_reasoner.py`
- [X] T040 Re-run the quality gates in `quickstart.md` (offline pytest, `ruff format --check .`, `ruff check .`, `mypy src`) and review FR-001–FR-019 and SC-001–SC-010 against the code; report skipped provider suites without starting a paid evaluation. Result: 566 passed, 5 skipped; `ruff format --check .` (after formatting `ui/app.py`), `ruff check .` and `mypy src` clean
- [X] T041 Real-model runs of `evals/car/` by a human (reports in `reports/haiku-class-schema/`, local, git-ignored): before the class-described schemas, Haiku extraction + Sonnet decision, 3 cases: 100% decision accuracy, 0 retries, validate p50 6.0 s. After them, Sonnet extraction + Sonnet decision: one run of 3 cases scored 66.7% (the track day claim returned COVERED instead of UNCERTAIN, once), a second run of 3×3 scored 100% (9/9, run-to-run consistency 100%, citation validity 100%, 0 invariant violations, validate p50 6.1 s). The second run used `scripts/run_evals.sh`. Not yet run on the new code: Haiku extraction. The opt-in sample tests (`tests/anthropic/`) were not run

## Phase 7: Anthropic only

- [X] T042 Remove Ollama: `reasoning/ollama_client.py`, the `OLLAMA_*` settings, `MODEL_PROVIDER`, `RUN_OLLAMA_TESTS`, the `ollama` pytest marker and `tests/ollama/`; `MODEL_TIMEOUT` replaces `OLLAMA_TIMEOUT`; `build_reasoner` builds two `AnthropicClient`s
- [X] T043 Remove the local context-size guard (`selection/tokens.py`, the oversized path of `AllClausesSelector`, `oversized_decision`, the `selection_oversized` debug event, the oversized eval case and the oversized-policy metric); Anthropic's own context-limit rejection still gives UNCERTAIN with `context_mode: oversized`
- [X] T044 Rewrite the Ollama-based tests (`test_backoff.py`, `test_backoff_flow.py`, config, provider and eval tests) for Anthropic only
- [X] T045 Amend the constitution to version 6.0.0 (Anthropic is the only provider) and update FR-027/FR-030 of spec 001, its plan, research, data model, quickstart and CLI contract, and the README

- [X] T046 Let the extraction model copy a condition's reporting deadline (`deadline {amount, unit}`); code verifies it against the clause text, parses digits or words, stores `deadline_amount` and `deadline_unit` on the clause and computes the verdict from them, keeping the pattern match as a fallback; tests in `tests/unit/test_policy_sections.py` and `tests/unit/test_conditions.py`

- [X] T047 Describe the answer classes once, in the classes: `Strict` models use attribute docstrings for field meanings, and `DescribedEnum` members carry when to choose them (`Decision`, `RestrictionVerdict`, `ConditionVerdict`, `ElementStatus`, `ConditionTarget`, `SpecialConditionEffect`); `reasoning/schema_text.py` renders them as compact text and `_ClassAdapter` puts that text in the prompt instead of DSPy's JSON schema; the decision instructions no longer repeat the meanings; tests in `tests/unit/test_schema_text.py`

## Phase 8: Reviewer run path and code hygiene

- [X] T048 Move every in-function import to the top of the file (76 in 14 test files) and enforce it with ruff rule `PLC0415` in `pyproject.toml` (constitution v6.1.0)
- [X] T049 Add `Dockerfile` (python 3.12-slim, uv from `uv.lock` with the `ui` extra, non-root user, `PYTHONPATH=/app` so `ui.client` imports under `streamlit run ui/app.py`, includes `src`, `ui` and `evals`), `.dockerignore` and `docker-compose.yml` (`api` with `/openapi.json` health check, data volume and `./reports` mount; `ui` waiting for a healthy API; key from `.env` at run time) per FR-019
- [X] T050 Add `scripts/run_evals.sh`: starts the API container if needed and runs `claim-eval` inside it (`--runs`, `--out`, `--cases`, `--policies`; `ANTHROPIC_EXTRACT_MODEL` and `ANTHROPIC_DECISION_MODEL` passed from the shell), default report folder `reports/docker-<timestamp>`, no bypass of the typed-`yes` gate
- [X] T051 Document "Run with Docker" in `README.md`; remove "containerization" from the out-of-scope lists (README, spec 001 FR/scope, constitution v6.2.0 principle XII and the technology constraints); update the README decision table
- [X] T052 [P] Add a README line for `scripts/run_evals.sh`
- [X] T054 Verified a full Docker eval run with `scripts/run_evals.sh` by a human (`reports/haiku-class-schema/eval-20261219T123114Z.md`: 3 cases × 3 runs, 100% decision accuracy)

- [X] T053 [P] Remove the ReAct leftovers: `test_locked_dspy_react_accepts_text_tool_turns_and_bounded_forced_submit` in `tests/unit/test_dspy_reasoner.py`, and the tool-call handling in `_text` of `reasoning/dspy_reasoner.py` (the logger filter was already gone)

- [X] T055 [P] Add the PARTIAL case `evals/car/cases/car-partial-intentional-damage.json` (sample policy): a rear-end collision the third party admits fault for (bumper and taillight, EUR 1,900, covered) plus a door dent the policyholder caused in anger (EUR 700, Article 5.1); expected PARTIAL with exclusion `Article 5.1`, claimed amount 2600. Loaded offline; not yet run against the model
- [X] T056 [P] Add `docs/explainer.html`, a self-contained page (no external requests) with one tab per endpoint (`POST /policies`, `POST /claims`, `POST /validate`) showing, step by step, what plain code does and what the model does, the input and the response, with a code and model step count; linked from `README.md`
- [X] T057 Sharpen the answer-class wording after the track day claim returned COVERED in 2 of about 15 real runs (the model read "no competitive element" as settling the exclusion while listing a check for the adjuster that could change the outcome): `RestrictionVerdict.MAY_APPLY` also covers wording that can reasonably be read in more than one way when the facts fit the restriction under one reading, and `Decision.UNCERTAIN` says a check that could change the outcome makes the result uncertain; generic wording, no insurer-specific text (`schemas.py`)
- [X] T058 Re-run the track day claim only (`scripts/run_evals.sh --only car-track-day-uncertain --runs 5`, by a human): `UNCERTAIN` in 5 of 5 runs, consistency 100%, 0 invariant violations (`reports/track-day-fix/`)
- [X] T060 Re-run the full car set with `scripts/run_evals.sh --runs 3` (by a human): 12 of 12 decisions correct across the four cases, consistency 100%, 0 invariant violations, 0 retries (`reports/docker-20261219-142400/`)
- [X] T059 [P] Add `--only CASE_ID` (repeatable) to `claim-eval` and `scripts/run_evals.sh` so one case can be re-run cheaply; an unknown id exits 2 with nothing run; tests in `tests/unit/test_eval_runner.py`
- [X] T061 Mask identifying details in the sample documents with randomly generated fictional values (holder name, date of birth, address, vehicle, plates, policy and claim numbers, police report number, third-party insurer and vehicles, places and the event name) in `tests/fixtures/` and `evals/car/`, keeping policy wording, dates and amounts; the fixtures and the eval cases stay identical. Not yet re-run against the real model
- [X] T062 Add the demo video `docs/demo-video.mov` (silent screen recording, about 3 minutes, 49 MB) and link it from the README

## Dependencies & Execution Order

- Phase 1 → Phase 2. Fixed-section extraction and re-extraction precede validation.
- Phase 2 → Phase 3 (select-then-judge). Phase 3 → Phase 4 (waiver rules share `decision.py`, `money.py`).
- Phase 5 needs Phases 2–4 for the real-sample cases; the paid-run gate (T035–T036) is independent.
- Phase 6 follows all stories. Phases 7 and 8 follow Phase 6 (Anthropic only, then the reviewer run path); T054 and T041 need a human with an API key.

## Notes

- The earlier clause-review work (tasks about tools, budgets, review records, segmentation) is superseded and removed, not replaced.
- Verification proves a value is in the document, not that the model chose the right section. Known limits: a liability limit inside the coverage block is not applied unless a limit clause states one amount; a claim with two heads is decided as one claim with one claimed amount.
- No default automated test may use a real model, API key or paid service. Do not create a commit without showing files and message and receiving an explicit yes.
