# Claim Coverage Validator

A backend REST service that decides whether an insurance claim is covered under a policy. It returns a structured decision with quotes from the policy as evidence, and it treats `UNCERTAIN` as a normal answer: when the wording is ambiguous or evidence is missing, it hands the case to a person instead of guessing.

> **Status: implemented.** The service, the CLIs, the offline test suite, the evaluation harness, a Docker setup and a [demo video](#demo) are in place. It was specified with [GitHub Spec Kit](https://github.com/github/spec-kit) (see `specs/`).

**New here?** Open [`docs/explainer.html`](docs/explainer.html) in a browser. It shows, for each of the three APIs, which steps are plain code and which are the language model. It needs no key or network.

## Contents

[Quick start](#quick-start-docker) · [What it does](#what-it-does) · [How it works](#how-it-works) · [Design principles](#design-principles) · [Evaluation results](#evaluation-results) · [Run locally](#run-locally-without-docker) · [Configuration](#configuration) · [Using the API](#using-the-api) · [Tests and evaluation](#tests-and-evaluation) · [Local commands](#local-commands) · [Web interface](#optional-web-interface) · [Project layout](#project-layout) · [Dependencies](#dependencies-and-why) · [Assumptions and trade-offs](#assumptions-and-trade-offs) · [Decisions not taken](#decisions-not-taken-out-of-scope) · [Retrieval design](#retrieval-design-all-clauses-in-context-selected-by-the-model)

## Quick start (Docker)

You need Docker and an Anthropic API key.

```bash
cp .env.example .env          # then put your key in ANTHROPIC_API_KEY
docker compose up --build     # API on http://localhost:8000, UI on http://localhost:8501
```

Open the UI, upload a policy and a claim from `tests/fixtures/` (for example `policy_homeowner.md` and `claim_covered.txt`), then validate them. The OpenAPI document is at http://localhost:8000/openapi.json.

- The key is read from `.env` when the container starts and is never copied into the image (`.dockerignore` excludes it).
- Policies and claims are kept in a Docker volume, so they survive `docker compose down`. `docker compose down -v` clears them.
- Policy and claim text is sent to Anthropic unchanged. Use only documents you are allowed to send to a hosted provider.

**Run the evaluation** (paid; it asks you to type `yes` before any model call):

```bash
scripts/run_evals.sh                      # the car set, one run per case
scripts/run_evals.sh --runs 3 --out reports/my-run
ANTHROPIC_EXTRACT_MODEL=claude-haiku-5-5 scripts/run_evals.sh   # cheaper extraction model
scripts/run_evals.sh --only car-track-day-uncertain --runs 5     # one case only (repeat --only for several)
```

The script starts the API container if needed, runs `claim-eval` inside it with the container's key and models, and writes the report to `./reports` on your machine. The offline tests are not in the image; see [Tests and evaluation](#tests-and-evaluation).

## What it does

| Endpoint | Purpose |
|----------|---------|
| `POST /policies` | Ingest a policy document, return a policy ID |
| `POST /claims` | Ingest a claim report, return a claim ID |
| `POST /validate` | Given a claim ID and policy ID, return a decision |

There is no endpoint that deletes data (clearing data is a [local command](#local-commands)).

| Decision | Meaning |
|----------|---------|
| `COVERED` | A coverage clause applies and no exclusion or unmet condition stops it. A deductible may apply. |
| `NOT_COVERED` | An exclusion applies, a required condition is not met, or nothing covers it. |
| `PARTIAL` | Part of the claim is covered and part is excluded, for example one claimed item. |
| `UNCERTAIN` | The wording is ambiguous or evidence is missing. A person should review it. |

The `/validate` response (abridged, illustrative):

```json
{
  "decision": "PARTIAL",
  "applicable_coverage": [{ "clause_id": "coverage" }],
  "applicable_exclusions": [{ "clause_id": "Article 5.1", "verdict": "applies" }],
  "deductible": "0", "covered_amount": "1900", "excluded_amount": "700", "payable_amount": "1900",
  "evidence": [{ "source": "clause", "clause_id": "Article 5.1", "quote": "Intentional damage caused by the policyholder" }],
  "confidence": 0.9,
  "context_mode": "full",
  "notes": "Deductible waived: not at fault and the third party is identified and insured."
}
```

`deductible`, `payable_amount` and the other amounts appear only for `COVERED` and `PARTIAL`.

| Result | HTTP |
|--------|------|
| `COVERED`, `NOT_COVERED`, `PARTIAL`, `UNCERTAIN` | 200 |
| Unknown policy or claim ID | 404 |
| Invalid input (empty, too large, control characters, unreadable file) | 422 (413 for a body over 5 MB, 415 for an unsupported content type) |
| Model provider unavailable or key rejected during validation | 503 `model_unavailable` |

## How it works

**The model chooses, code enforces.** The language model copies text and judges meaning. Plain code verifies every copied value against the document, parses dates and money, and does all the arithmetic.

```
POST /policies, /claims   read file -> store text (pending) -> [model] copy sections
                          -> check every value is in the text -> parse dates and money -> store (ready)

POST /validate            load both (404 if unknown) -> make sure both are extracted
                          -> eligibility: holder, policy period, deadlines          (code)
                          -> [model] select the relevant clauses                    (call 1)
                          -> [model] judge: verdicts, excluded items, quotes        (call 2)
                          -> verify quotes, ids, verdicts                           (code)
                          -> apply the rules, compute deductible and payable        (code)
```

- **Ingestion.** A document is stored first with `extraction_status: pending`. The extraction model reads it and the status becomes `ready` (or `failed` if its output cannot be verified). If the provider is unavailable the document stays stored and pending; the response includes its ID and `model_status: model_unavailable`. Extraction is retried at validation time or with `claim-extract`. Every extracted value must appear in the document text (ignoring whitespace) or it is dropped and listed in `dropped_fields`.
- **Validation** is a fixed pipeline, not an agent, with two model calls. Unknown IDs return 404 before any model call. Code checks that the claimant matches the policyholder, the incident date is inside the policy period and mechanical deadlines are met; a clear failure ends the request without a model call. Then code verifies every cited quote, every exclusion, condition and endorsement verdict, and computes all money. Failed checks give `UNCERTAIN` with an explanation.
- **The model never states an amount.** It names clause IDs and claimed-item numbers; code works out the rest.
- **Answer classes describe themselves.** The classes the model answers with carry the meaning of each field and each allowed value, and the prompt is generated from them (see `specs/003-section-extraction-validation/design-answer-classes.md`).

## Design principles

- Decisions are grounded in cited policy text, and every quote must appear in the stored policy.
- `UNCERTAIN` is a valid outcome, not an error.
- The model sits behind an interface (`CoverageReasoner`, `ModelClient`), so tests run without an API key.
- Policy and claim text is untrusted data, never instructions.
- Tests use invented documents. The real-sample motor policy lives in clearly labelled places (`tests/fixtures/policy_car.txt` and `evals/car/`) and is used only by the opt-in real-model tests and the separate car evaluation.

## Evaluation results

The car set (`evals/car/`) runs the sample motor policy against labelled claims. These are the runs a person made against the real Anthropic models; the reports are local (`reports/`, git-ignored).

| Code version | Extraction / decision model | Cases × runs | Decision accuracy | Notes |
|--------------|-----------------------------|--------------|-------------------|-------|
| Before class-described schemas | Haiku / Sonnet | 3 × 1 | 100% | No retries; validate p50 6.0 s |
| After class-described schemas | Sonnet / Sonnet | 3 × 1 | 66.7% | The track day claim returned `COVERED` instead of `UNCERTAIN` once |
| After class-described schemas | Sonnet / Sonnet | 3 × 3 | 100% (9/9) | Run-to-run consistency 100%, citation validity 100%, 0 invariant violations, validate p50 6.1 s |
| Same, with the fourth (PARTIAL) case | Haiku / Sonnet | 4 × 3 | 91.7% (11/12) | The partial case passed 3/3. The track day claim returned `COVERED` once (the model read "no competitive element" as settling the exclusion) |
| After sharpening the `may_apply` and `UNCERTAIN` wording | Haiku / Sonnet | track day only × 5 | 100% (5/5) | Every run `UNCERTAIN`, consistency 100%, validate about 7 s |
| Same, full car set (run with `scripts/run_evals.sh`) | Haiku / Sonnet | 4 × 3 | 100% (12/12) | Consistency 100%, 0 invariant violations, 0 retries, validate p50 about 7 s |

The track day claim is a borderline case: the policy wording does not say whether a casual, non-competitive track day counts as a "competitive driving event". It flipped in 2 of about 15 runs before the wording change and in none of the 8 runs after it (5 on that case alone and 3 in the full set). The other three cases stayed correct in the full set.

## Run locally (without Docker)

Prerequisites: Python 3.12, [`uv`](https://docs.astral.sh/uv/), Git and an Anthropic API key.

```bash
export ANTHROPIC_API_KEY='your Anthropic API key'   # never written to the repository

uv venv .venv
source .venv/bin/activate
uv sync --frozen

uvicorn claim_validator.api.main:create_default_app --factory --port 8000
```

`uv.lock` is committed and the package index is declared in `pyproject.toml`, so `uv sync --frozen` recreates the same environment for everyone.

> If your shell sets `UV_DEFAULT_INDEX` (for example to a private index), it overrides the project's index and may fail with `401 Unauthorized`. Run `unset UV_DEFAULT_INDEX` first, or prefix the command with `env -u UV_DEFAULT_INDEX`.

To run the API and the web interface together: `uv sync --extra ui && python scripts/quick_run.py` (API on :8000, UI on :8501; Ctrl-C stops both).

## Configuration

Everything is configured with environment variables. The key is read only from the environment and is never stored, logged or returned.

| Variable | Default | Purpose |
|----------|---------|---------|
| `ANTHROPIC_API_KEY` | unset | Anthropic key; environment only |
| `ANTHROPIC_MODEL` | `claude-sonnet-5-5` | Default Anthropic model for both roles |
| `ANTHROPIC_EXTRACT_MODEL` | `ANTHROPIC_MODEL` | Optional extraction-role override |
| `ANTHROPIC_DECISION_MODEL` | `ANTHROPIC_MODEL` | Optional decision-role override |
| `MODEL_TIMEOUT` | `300` | Per-request model timeout in seconds |
| `MODEL_MAX_RETRIES` | `2` | Extra attempts when the model's output fails validation |
| `MODEL_TRANSIENT_RETRIES` | `3` | Retries after transient model failures |
| `MODEL_BACKOFF_BASE_SECONDS` | `0.5` | First exponential-backoff delay, with jitter |
| `MODEL_BACKOFF_MAX_SECONDS` | `8` | Maximum backoff delay |
| `CLAIM_DB_PATH` | `./data/claims.db` | SQLite file (git-ignored) |
| `CLAIM_DEBUG_DOCUMENTS` | `false` | Opt in to sensitive local document and extraction logs |
| `RUN_ANTHROPIC_TESTS` | unset | Set to `1` with `ANTHROPIC_API_KEY` to run the real Anthropic suite |

Requests use temperature 0 where the model accepts it; Anthropic does not expose a seed parameter.

**Local environment file.** Copy `.env.example` to `.env` and edit it. `.env` is ignored by Git and must never be committed. Docker Compose reads it directly. For a local run the service reads process environment variables only, so export the file first:

```bash
cp .env.example .env
set -a; source .env; set +a
```

**Sensitive document debugging.** Document logs are off by default. To enable them for one local session:

```bash
CLAIM_DEBUG_DOCUMENTS=true uvicorn claim_validator.api.main:create_default_app --factory --port 8000
```

Records go to standard error and include submitted policy and claim text, model-proposed extractions, policy text outside proposed clauses and data written to storage, with document IDs and attempt numbers. **They can contain personal, financial or secret information**, so use only safe local data, and remember that terminal output and log files can persist. Unset the variable and restart to turn them off. `claim-extract` supports the same switch.

## Using the API

Accepted inputs: JSON `{"text": "..."}`, plain text, Markdown, `.docx` and `.pdf` (text only; scanned PDFs are rejected). Upload a file as the raw request body with its content type and an optional `X-Filename` header:

```bash
curl -s -X POST localhost:8000/policies -H 'Content-Type: text/markdown' \
     -H 'X-Filename: policy.md' --data-binary @tests/fixtures/policy_homeowner.md
curl -s -X POST localhost:8000/policies -H 'Content-Type: application/pdf' --data-binary @policy.pdf
curl -s -X POST localhost:8000/claims -H 'Content-Type: text/plain' \
     --data-binary @tests/fixtures/claim_covered.txt
curl -s -X POST localhost:8000/claims -H 'Content-Type: application/json' \
     -d '{"text": "Claimant: Maria Alvarez\nDate of Incident: 10 March 2026\nEstimated Damage: $4,200.00\n..."}'
curl -s -X POST localhost:8000/validate -H 'Content-Type: application/json' \
     -d '{"claim_id": "clm_...", "policy_id": "pol_..."}'
```

The claimed amount is determined in code, in this order: an explicit `claimed_amount` in the JSON body, a labelled field such as `Estimated Damage: $4,200.00`, a single unambiguous currency figure, otherwise none. Lines such as `Item - Door dent: EUR 700` are parsed as claimed items.

## Tests and evaluation

```bash
pytest                                      # offline, deterministic; 566 tests, no model server or API key
RUN_ANTHROPIC_TESTS=1 pytest -m anthropic   # opt-in real Anthropic flow; requires ANTHROPIC_API_KEY
```

The real Anthropic suite is skipped by default and asserts properties (decision class, verbatim citations, schema validity, invariants), never exact wording. The default suite uses scripted clients and sends nothing to a model provider.

**Format, lint and type check** (all must pass before work is considered done):

```bash
ruff format --check .
ruff check .
mypy src ui
pytest
```

### Running the evaluation

```bash
claim-eval --runs 3        # reads evals/cases, writes reports/eval-<time>.json and .md
```

It runs labelled, invented cases (`evals/cases/`) through the real pipeline and models and reports decision accuracy, UNCERTAIN precision and recall, citation validity, clause and exclusion match (including inline exceptions), extraction accuracy, eligibility and condition accuracy, invariant violations, run-to-run consistency, injection-twin agreement, latency and backoff retries per model stage. It needs the Anthropic API key.

`claim-eval` warns that the evaluation may incur charges and requires an interactive `yes` before it builds or calls the provider. A decline, a missing answer or a non-interactive run cancels it. Paid evaluations must be started by a person; AI coding agents must not start them. The prompt prevents accidental runs but cannot verify who typed the confirmation.

### The car policy evaluation

A second, separate set checks the sample motor policy against four claims from the real-sample set. It lives in `evals/car/` so the default invented set and its tests are unaffected, as the constitution (principles VI and VII) requires.

```bash
claim-eval --cases evals/car/cases --policies evals/car/policies --runs 3 --out reports
```

| Case | What happens | Expected decision | Expected exclusion |
|---|---|---|---|
| `car-rear-end-covered-waiver` | CLM-2024-97345: rear-ended, the other driver admits fault | `COVERED`, deductible waived | none |
| `car-dui-not-covered` | CLM-2024-50385: BAC 0.9 confirmed by the police | `NOT_COVERED` | Article 5.3 (driving under the influence) |
| `car-track-day-uncertain` | CLM-2024-98096: open track day at Northvale | `UNCERTAIN` | Article 5.2 (closed-circuit events) |
| `car-partial-intentional-damage` | CLM-2024-19195: rear-ended, then the policyholder dents the door in anger (items EUR 1,900 and EUR 700) | `PARTIAL` | Article 5.1 (intentional damage) on the dent |

The names, numbers, addresses, vehicles, insurers and places in these documents are randomly generated replacements; the policy wording, dates and amounts are unchanged.

Each case also checks the extraction (holder, policy number, period, claimant, incident date, claimed amount and clause kinds). The first three use claims from the real sample set; the partial case is an invented claim written against the same policy. The same policy and the first three claims are used by the opt-in tests in `tests/anthropic/test_real_flow.py` (fixtures in `tests/fixtures/`). A person must start any paid Anthropic run.

## Local commands

Command-line tools only; none is exposed through the REST API.

```bash
claim-reset --all --yes        # or --policies / --claims; asks to confirm without --yes; prints what was removed
claim-extract --all            # retry extraction for pending or failed documents (--policies, --claims, --id ID)
```

## Optional web interface

A Streamlit interface runs separately from the API and only calls its three public endpoints. It has **Policy**, **Claim** and **Validate** tabs. The first two accept a file or pasted text and show the returned ID, extraction status and extracted fields. Validate accepts created or typed IDs and shows the decision, coverage, exclusions, deductible, evidence and notes; `UNCERTAIN` is clearly marked for human review. The interface has no data-clearing control and never reads the model API key.

Docker Compose starts it for you. To run it by hand, start the API in one terminal, then:

```bash
uv sync --extra ui
streamlit run ui/app.py       # reads the API address from CLAIM_API_URL (default http://localhost:8000)
```

## Project layout

```
.env.example          environment-variable template; copy to ignored .env
Dockerfile, docker-compose.yml, .dockerignore   run the API and UI in containers
scripts/              quick_run.py (API + UI together), run_evals.sh (evaluation in Docker)
docs/explainer.html   interactive page: what each API does, code versus model
docs/demo-video.mov   silent screen recording of the three sample claims
src/claim_validator/  service code, one package per component (see specs/.../plan.md)
ui/                   optional Streamlit UI; separate from the API service
tests/                unit, integration (offline), and opt-in provider/UI suites
evals/                invented policies and cases for claim-eval (evals/car: motor policy set)
specs/                Spec Kit specification, plan, research, data model, contracts, tasks
.opencode/ .specify/  Spec Kit scaffolding (generated); the constitution is in .specify/memory/
```

## Dependencies and why

Every dependency is a supply-chain risk, so the list is short and everything else is the standard library (SQLite, HTTP client, `.docx` parsing, date and money handling).

| Package | Why |
|---------|-----|
| `fastapi`, `uvicorn` | HTTP server, request validation, error mapping and the generated OpenAPI document |
| `pydantic` | Strict schemas for the API and for model output (also required by FastAPI and DSPy) |
| `dspy` (pinned in `uv.lock`) | The required reasoning framework; imported by exactly one module (`reasoning/dspy_reasoner.py`), used for extraction and the decision with no tools |
| `pypdf` | PDF text extraction; pure Python, no standard-library equivalent |
| `streamlit` (optional `ui` extra, pinned in `uv.lock`) | Separate three-tab web interface; not needed by the service or default tests |
| `pytest`, `ruff`, `mypy` (dev only) | Tests, format and lint, static types |

DSPy 3.5.0 brings 14 further packages (among them `requests`, `jsonschema`, `orjson`, `diskcache`, `gepa`, `cloudpickle`, `pyyaml`, `tqdm`, `regex` and `json-repair`); `uv tree --package dspy` lists them. LiteLLM is not installed.

## Assumptions and trade-offs

- **All clauses in context.** Reliable for exclusions, but a request larger than the model context limit gives `UNCERTAIN` instead of an answer.
- **Policy sections are identified by the extraction model**, not by code. It returns fixed sections: identification, policyholder, insured risk, financial terms, the coverage block, the exclusions and the special conditions. Code only verifies the answer against the unchanged text: every value must be found in the policy, ignoring whitespace only, and the stored text is the policy's own characters. Header values that cannot be found are dropped and listed in `dropped_fields`. Coverage, exclusion or condition text that cannot be found is sent back to the model and, if it still fails, extraction is `failed` with an `extraction failed:` error; at least one of them must be returned. The sections become the clauses used for validation: `coverage` (one block), `deductible`, each exclusion by its own number (`Article 5.1`) and each special condition (`S1`, ...).
- **Extraction trade-offs.** The model re-emits parts of the policy text, so very long sections can exceed a model's output limit and fail extraction explicitly. Policy text outside the fixed sections (definitions, claims procedure) is not stored. Different runs may extract the same policy slightly differently. A reporting deadline in a condition is copied by the model and verified by code; policies extracted before that field existed use a pattern match until they are re-extracted. Data stored by an earlier extraction format must be cleared (`claim-reset --all`).
- **Known limits.** The coverage block is one clause, so a liability limit inside it is not applied unless a limit clause states one amount, and a claim with two heads (own damage and third-party liability) is decided as one claim with one claimed amount.
- **Quotes may differ from the model's output by whitespace only.** The quote returned is the policy's own text.
- **Eligibility is strict but cautious.** Names that clearly differ give `NOT_COVERED`; initials, partial overlaps, company names and missing values give `UNCERTAIN`. Only date-based reporting deadlines ("within 30 days of the incident") are checked mechanically.
- **Ambiguous dates** such as `03/04/2026` are treated as unknown, never guessed.
- **A decision is computed on demand** and not stored.
- **Model output is never trusted:** schemas are strict, quotes are verified, exclusions need a verdict each, and money is computed in code.
- **Prompt injection.** Policy and claim text is data. It is fenced in per-request random delimiters, the model has no tools, network or file access, output must pass a strict schema and verbatim citation checks, and instruction-like phrases are flagged in `notes` as a signal only. The stored text is never rewritten.
- **Not in scope:** authentication, multi-model routing (LiteLLM), hosted observability, OCR for scanned PDFs, multipart form uploads.

## Decisions not taken (out of scope)

These were considered and deliberately left out of this version.

| Not implemented | Why | Revisit when |
|-----------------|-----|--------------|
| **LiteLLM for multi-model routing** | The service uses Anthropic only, with separate extraction and decision models, and does not route between providers or add automatic fallbacks. A routing layer would add a dependency and attack surface. (DSPy may use LiteLLM internally; this project does not use it directly for dynamic routing.) | Adaptive routing or provider fallbacks become a requirement. |
| **Docker as the only way to run** | Docker is offered (see the quick start), but a `uv`-managed `.venv` still works and is what development uses. | The service is deployed to shared or production infrastructure, or CI needs a published image. |
| **Personal-data masking** | Out of scope for this version. Documents are sent to Anthropic unchanged, so the policy and claim text, including personal data, go to that provider. | Real customer data is used. Then mask and restore around every call (role placeholders such as policyholder and claimant), and add NER as an optional extra for names that appear only in free text. |
| **Re-ranker and retrieval fallback** | Policies are passed to the model whole, so there is no retrieval step to rank or re-rank. Retrieval would only add a way to miss a clause. See [Retrieval design](#retrieval-design-all-clauses-in-context-selected-by-the-model). | Policies regularly exceed the model context window, or cross-policy search is needed. Then use hybrid retrieval with RRF, and consider a re-ranker if the evaluation shows missed clauses. |

The Docker setup needed no code change: the configuration is all environment variables, and the container only needs outbound HTTPS to the Anthropic API.

## Retrieval design: all clauses in context, selected by the model

Policy extraction sends the **whole policy text** to the configured model. Validation then works on the stored clauses, not on the raw policy. One selection call sends **all stored clauses** (not the header details such as holder, date of birth, address or premium) and the extracted claim facts, and picks the clauses that belong to the claim. The full claim text is added to that call only when extraction could not verify some claim fields. The decision call sends **only the selected clauses** and the extracted claim facts. There is no configured context budget: the service relies on the selected Anthropic model's context limit.

Selection may leave out clauses that have nothing to do with the claim, including an exclusion. The judge must give a verdict for every selected exclusion and condition, and code checks that it did. If Anthropic rejects a request because it exceeds the model context limit, the result is **UNCERTAIN** with a note saying so. Context-limit rejections are not retried, and text is never truncated.

Clause selection sits behind a `ClauseSelector` interface with a single implementation that returns all clauses; the model call picks from them. Retrieval can be added behind that interface without changing the pipeline.

**Production path (documented, not built):** hybrid retrieval (BM25 plus embeddings merged with Reciprocal Rank Fusion), an optional re-ranker, cross-policy search, a background extraction queue and stored decision history. Exclusions, conditions and endorsements would still always be included. RRF is preferred because it uses only ranks, so lexical and semantic scores never need calibrating, and it adds no model or latency.

## Spec Kit workflow

The project was built with Spec Kit. In your agent, run the commands in order:

1. `/speckit.constitution`: project principles
2. `/speckit.specify`: what and why
3. `/speckit.clarify` (optional): resolve ambiguities
4. `/speckit.plan`: stack and architecture
5. `/speckit.tasks`: task breakdown
6. `/speckit.implement`: build

To regenerate the scaffolding:

```bash
uvx --from git+https://github.com/github/spec-kit.git specify init --here --force --non-interactive --integration opencode
```

If `uv` is configured with a private package index that returns `401 Unauthorized`, add `--default-index https://pypi.org/simple` after `uvx`.

## Demo

[`docs/demo-video.mov`](docs/demo-video.mov) is a silent screen recording (about 3 minutes, 49 MB) of the service running end to end against the three sample claims: the rear-end collision (`COVERED`), the driving-under-the-influence claim (`NOT_COVERED`) and the track day (`UNCERTAIN`). If your browser does not play it in place, download it.
