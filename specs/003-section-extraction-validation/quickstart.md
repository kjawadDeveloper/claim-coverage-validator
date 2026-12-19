# Quickstart: Verify Sectioned Extraction and Select-then-Judge Validation

This guide validates the feature as built. See [the validation contract](contracts/validate.md) and
[the data model](data-model.md). The earlier clause-review agent was removed; nothing here refers to it.

## Prerequisites

- Python 3.12 and the project's `uv`-managed `.venv`; install the lockfile with `uv sync --frozen`.
- Run from the repository root. Default tests use invented data and scripted model clients.
- The default verification must not contact a model server or hosted provider. Unset provider
  opt-in flags and the API key; no paid Anthropic request is authorized by this guide.

## Quality gates

Current default suite: 566 offline tests (5 real-model tests skipped) with scripted model clients; real-model suites are skipped.

```bash
env -u ANTHROPIC_API_KEY -u RUN_ANTHROPIC_TESTS \
  uv run pytest
uv run ruff format --check .
uv run ruff check .
uv run mypy src
```

Expected: the default suite passes offline. If the shell sets an incompatible private
`UV_DEFAULT_INDEX`, prefix `uv` with `env -u UV_DEFAULT_INDEX` as the README documents. An earlier
baseline noted a formatting issue in `ui/app.py`; re-check the current state before relying on that.

## Focused regression scenarios

With scripted model outputs and invented documents:

1. A policy extraction fills the fixed sections; every stored value is the document's own slice;
   an unverifiable header value is dropped and listed in `dropped_fields`.
2. Unverifiable or missing coverage, exclusion or condition text is retried, then extraction fails
   with an `extraction failed:` error and stores no unverified clauses.
3. The sections become clauses: `coverage`, `deductible`, exclusions and special conditions.
4. A claim extraction parses dates and money in code and keeps the claimant statement out of the
   evidence.
5. A READY policy without the current `extraction_version` is re-extracted before validation.
6. Validation selects clauses with one call (an unknown id gives UNCERTAIN) and judges with one
   call over only the selected clauses and the claim facts.
7. UNCERTAIN is returned for ambiguous wording, partly matching criteria and missing corroboration.
8. A deductible-waiver condition never gates coverage: satisfied gives deductible 0 and payable =
   claimed; unconfirmed keeps the full deductible and adds the waiver note.
9. `POST /validate` response fields, evidence rules, amount invariants and errors are unchanged.
10. `claim-reset` counts and removes data stored in an old format.

## Real-sample checks (opt-in, human-initiated)

The sample motor policy (`tests/fixtures/policy_car.txt`) is a labelled real sample. Opt-in tests in
`tests/anthropic/test_real_flow.py` expect `claim_track_day.txt` UNCERTAIN (Article 5.2),
`claim_dui_barrier.txt` NOT_COVERED (Article 5.3) and `claim_rear_end.txt` COVERED with deductible 0
(waiver). The separate eval set runs with:

```bash
claim-eval --cases evals/car/cases --policies evals/car/policies
```

## Actual model evaluation

`claim-eval` evaluates labelled cases with the configured Anthropic models. It is paid: the human
operator launches the command, reads the charge warning and types `yes` before any paid call; declined, absent or
non-interactive confirmation aborts, and no flag or environment variable bypasses it. AI coding
agents must not start paid evaluations. Do not run a paid evaluation as part of this quickstart or
its automated tests.

## Run with Docker

```bash
cp .env.example .env            # set ANTHROPIC_API_KEY
docker compose up --build       # API :8000, UI :8501
scripts/run_evals.sh            # paid; asks you to type yes; reports in ./reports/docker-<timestamp>
```

Check that the UI shows the Policy, Claim and Validate tabs, `curl localhost:8000/openapi.json`
returns 200, and the image has no `.env`. Do not run the evaluation as part of automated tests.
