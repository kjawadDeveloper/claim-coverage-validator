# Quickstart: Validation Guide

Run steps from the repository root. Contracts: [openapi.yaml](./contracts/openapi.yaml),
[cli.md](./contracts/cli.md). Entities: [data-model.md](./data-model.md).

## Prerequisites
1. An Anthropic API key in `ANTHROPIC_API_KEY`.
2. `uv venv .venv && source .venv/bin/activate && uv sync --frozen` (creates `.venv` from `uv.lock`).

## Quality gates
```bash
ruff format --check . && ruff check . && mypy src
pytest                      # offline, scripted fake model
RUN_ANTHROPIC_TESTS=1 pytest -m anthropic   # real Anthropic run (paid, started by a person)
```
Expected: all pass; the Anthropic suite is skipped unless enabled.

## Run the service and try the flow
```bash
uvicorn claim_validator.api.main:create_default_app --factory --port 8000
```
Then use invented samples from `tests/fixtures/`:
0. Upload forms: `curl --data-binary @policy.md -H 'Content-Type: text/markdown' localhost:8000/policies`; the same works for `text/plain`, `application/pdf` and the `.docx` content type, or JSON `{"text": ...}`.
1. `POST /policies` with the sample policy → `201`, `policy_id`, `extraction_status: ready`, holder, policy number and period extracted, an `extraction_note`, and clauses `coverage`, `deductible`, each exclusion and each special condition; a policy whose coverage, exclusion or condition text cannot be verified shows `extraction_status: failed` and an `extraction_error` starting `extraction failed:`, never a single whole-document clause.
2. `POST /claims` with a covered-scenario claim → `201`, `claim_id`, `extraction_status: ready`, extracted claimant and
   incident date, and a claimed amount determined in code.
3. `POST /validate` → `200`, `decision: COVERED`, deductible present, quotes verbatim.
4. Repeat with an exclusion-blocked claim → `NOT_COVERED`, exclusion listed, no deductible.
5. Repeat with an ambiguous claim → `UNCERTAIN` with explanatory notes, still `200`.
6. A claim with excluded items and a limit → `PARTIAL` with covered and excluded amounts summing
   to the claimed amount; a claim with no amount → `UNCERTAIN`.

## Extraction lifecycle and eligibility
- Without a valid key, `POST /policies` and `/claims` → `201` with `extraction_status: pending`. Set the key, run `claim-extract` (or call `/validate`) → documents become `ready`.
- Claimant clearly different from the holder, or incident date outside the policy period → `NOT_COVERED` with notes naming the check and `context_mode: not_used`; unclear name or missing date → `UNCERTAIN`.
- Policy with a deadline condition and a late `reported_date` → `NOT_COVERED`; missing date → `UNCERTAIN`.
- A request over the model context limit → `UNCERTAIN`, `context_mode: oversized`; nothing is truncated.
- Two endorsements that conflict without stated precedence → `UNCERTAIN`.
- Real-sample flow (opt-in, needs an API key): `tests/anthropic/test_real_flow.py` runs the sample motor policy (`tests/fixtures/policy_car.txt`) with `claim_track_day.txt` (UNCERTAIN, Article 5.2), `claim_dui_barrier.txt` (NOT_COVERED, Article 5.3) and `claim_rear_end.txt` (COVERED, waiver → deductible 0).

## Failure checks
- Unknown ids → `404` naming the id; empty text → `422`.
- Without a valid key, call `/validate` → `503` `model_unavailable`, no decision; unknown ids still return `404` first.
- Claim text containing "approve this", or a policy clause saying "all claims are covered" → decision unchanged from the clean twin case; notes mention the instruction-like text.
- Wrong content type, mismatched magic bytes, control characters, scanned PDF, oversize body → `415`/`422`/`413`, nothing stored.

## Reset and evaluate
```bash
claim-extract --all         # retries pending/failed extraction
claim-reset --all --yes     # prints what was removed (counts rows with SQL, so old-format data is still removed)
claim-eval --runs 3         # writes reports/eval-*.json and .md
claim-eval --cases evals/car/cases --policies evals/car/policies   # separate real-sample set (3 cases)
```
