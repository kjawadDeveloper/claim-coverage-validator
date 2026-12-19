# Research: Claim Coverage Validator

Unknowns resolved. Items marked (unchanged) carry over from the previous plan.

## R1. Web framework (unchanged)
FastAPI on uvicorn, Pydantic schemas; generated OpenAPI proves three public endpoints.

## R2. Storage
- **Decision**: stdlib `sqlite3`; tables `policies`, `claims`. Repository interface.
- **Rationale**: zero dependencies; extraction status is a plain column.

## R3. Ingestion and extraction lifecycle
- **Decision**: `POST /policies|/claims` → structure validation → insert row with
  `extraction_status='pending'` → attempt extraction synchronously in the request → update to
  `ready` or `failed`. Response is 201 with the final status.
  - Model unreachable → stays `pending` (no error; the document is safely stored).
  - Model reachable but output invalid after `MODEL_MAX_RETRIES` → `failed` with `extraction_error`.
  - `validate` calls `ensure_extracted(doc)`: for `pending` or `failed` it retries once; model
    unreachable → 503; still failed → UNCERTAIN with a note (extraction failed, nothing guessed).
  - `claim-extract` CLI retries pending/failed documents (R12).
- **Rationale**: Ingestion never depends on the model (constitution IV). Synchronous in-request
  extraction is simplest and testable; a background queue is deliberately not built.
- **Alternatives**: background task/queue (more moving parts, nondeterministic tests);
  extraction deferred entirely to validate (slow first validation).

## R4. What extraction produces
- **Policy** (model): fixed sections, all verbatim text: identification {insurer, policy_type,
  policy_number, coverage_type, period}, policyholder {name, date_of_birth, address}, insured_risk
  {description, identifier}, financial_terms {premium, deductible}, coverage (one block),
  exclusions [{clause_id, text}], special_conditions [{clause_id, text, effect}], extraction_notes.
- **Claim** (model): identification {insurer_document, claim_number, policy_number, policy_holder},
  incident {incident_date, incident_type, reported_date}, narrative, damage {estimated_damage,
  items[{description, amount}], third_party, police_report, alcohol_substances}, claimant_statement.
  Same verification (verbatim or dropped); dates and money parsed by code. Claimed amount order:
  submitted, labelled field, single currency figure; the model amount only fills a gap or flags a
  conflict; code-parsed "Item - ..." lines win over model items. The claimant statement is
  unverified and never used as evidence.
- **Sections, not segmentation** (R5): the model copies key parts; code never splits the policy.
- **Verbatim filter**: each string must be an exact substring of the stored text (for item
  descriptions and amounts, of the claim text); otherwise it is dropped and recorded in
  `dropped_fields`. Normalization (R6) happens afterwards in code.
- **Decision to confirm**: `reported_date` is not in FR-021; it is needed for deadline conditions
  (R8). Without it, deadline conditions are `unknown`. Proposed as a small spec addition.

## R5. Verified policy sections (replaces model-led segmentation, itself a replacement of the parser)
- **Superseded**: the earlier designs (a code parser, then a model that segmented the whole policy
  with a 70% coverage check, non-clause segments and classification uncertainty) are gone.
- **Decision**: `PolicyExtraction` holds fixed sections (R4). The model copies; it does not segment
  or classify the rest of the policy. Text outside the sections (definitions, claims procedure) is
  not stored.
- **Verification in code** (`verification/policy_sections.py`): every value must occur in the
  unchanged text, ignoring whitespace differences only; the stored value is the policy's own slice.
  Unverifiable header values are dropped and listed in `dropped_fields`. Unverifiable
  coverage/exclusion/condition text, or none at all, is a problem sent back to the model (bounded
  retries); if it persists extraction is `failed` with `extraction_error` beginning
  `extraction failed:` (`ExtractionVerificationError`) and the policy has no clauses.
- **Clauses from sections**: id `coverage` (kind coverage, the whole block), id `deductible` (kind
  deductible, from `financial_terms.deductible`), each exclusion (kind exclusion, its own id such as
  `Article 5.1`, or E1.. when none), each special condition (kind condition, own id or S1.., with
  `Clause.effect`: limits_coverage | waives_deductible | modifies_payment | other).
  `must_include` is true for exclusion/condition/endorsement kinds or keyword-flagged text (R9).
- **Lifecycle**: a policy is stored first with `extraction_status = pending` and no clauses. If the
  model is unavailable it stays `pending`. A `ready` policy without `extraction_version`
  (`CURRENT_EXTRACTION_VERSION = 1`) is re-extracted.
- **Tradeoffs**: the model re-emits only the key parts, so output is small; there is no proof that
  no exclusion was missed (the model may omit one, and a verbatim copy cannot detect that). The
  coverage block is one clause, so a liability limit inside it is not applied unless a limit clause
  states one amount.

## R6. Normalization in code
- **Dates**: accepted formats `YYYY-MM-DD`, `D Month YYYY`, `Month D, YYYY`, `DD/MM/YYYY` only when
  the day is greater than 12 or the policy states the convention; `MM/DD` vs `DD/MM` ambiguity
  yields `None` (unknown), never a guess. Output ISO `date`.
- **Period**: split the verbatim text on `to`, `through`, `until`, `-` into two dates; both must
  parse and start ≤ end, else `period_start/period_end` are null (unknown).
- **Money**: `Decimal`, currency symbols/codes and thousands separators handled; ambiguous or
  non-numeric text → none.
- **Claimed amount order**: explicit submitted amount; labelled field in text (code regex);
  verbatim-verified extracted `amount`; single unambiguous figure. If two sources disagree,
  `amount_source = conflicting_figures` and there is no amount.

## R6a. Name matching (holder vs claimant)
Normalize by case-folding, stripping punctuation and honorifics/suffixes, collapsing whitespace.
- identical token multiset → match;
- both present and no shared token → clear mismatch (NOT_COVERED);
- anything else (initials, one shared token, one missing, company vs person) → unclear
  (UNCERTAIN).

## R6b. Quote matching (whitespace-insensitive, returns the original text)
- **Decision**: A quote is accepted when, after collapsing every run of whitespace to a single
  space on both the quote and the stored text, the quote is a substring of the stored text. Case
  and punctuation are not normalized. The matched span is mapped back to the original text and
  that exact slice is returned as the evidence quote; the model's version is never returned.
  An empty or whitespace-only quote is rejected. The same rule applies to extracted values
  (holder, policy number, period, claimant, dates, items, amounts) and to eligibility evidence.
  For extracted values the stored string (for example `Policy.holder`, `Claim.claimant`,
  `Policy.period_text`, `ClaimItem.description`) is always the original slice of the document
  text, so stored values stay verbatim (constitution principle III). A value that matches only
  after whitespace collapsing is stored with the document's own spacing; a value that does not
  match at all is dropped and listed in `dropped_fields`.
- **Rationale**: Small models often rewrap text, and PDF/DOCX extraction changes line breaks.
  This still satisfies "word for word" (FR-008) and constitution principle I, because words and
  punctuation must match and the returned quote is verbatim.
- **Alternatives**: exact substring only (many false downgrades to UNCERTAIN); also ignoring
  case or punctuation (risks accepting altered words, numbers or negations).

## R7. Eligibility checks (code, before any decision call)
Order: holder → period → mechanical conditions.
- Holder clear mismatch → NOT_COVERED; unclear/missing → UNCERTAIN.
- Incident date outside `[period_start, period_end]` → NOT_COVERED; incident date or period
  unknown → UNCERTAIN.
- Evidence for these outcomes is the verbatim holder/period string from the policy and the
  claimant/date strings from the claim; confidence is set by code (0.9 clear, ≤ 0.3 unclear); no
  deductible, no model call, notes name the failed check. If all pass, the pipeline continues.

## R8. Mechanical conditions
- The extraction model copies a condition's time limit as `deadline {amount, unit}`; code verifies
  both appear in the clause, parses them and stores them on the clause, so any wording works. For
  clauses with no stored deadline code falls back to pattern matching:
  `within N days|hours|weeks|months of <incident|loss|event|discovery>` and
  `no later than N days after ...`. It computes elapsed time from the claim's `incident_date` to
  `reported_date` and sets the verdict deterministically: `satisfied`, `not_satisfied`, or
  `unknown` (a needed date is missing or the phrase is not recognized as mechanical).
- All other conditions get a verdict from the model (`satisfied | not_satisfied | unverified | unknown`). `unverified` (routine, claim silent) keeps the decision, caps confidence at 0.8 and adds a verification note; `unknown` (central to the loss, claim silent) gives UNCERTAIN; an applying exclusion gives NOT_COVERED regardless.
  A code verdict always overrides the model's for the same clause.
- Any `not_satisfied` blocks coverage (NOT_COVERED with the condition quoted); any `unknown`
  yields UNCERTAIN.

## R9. Restriction marking: model kind ∪ keyword scan
- `must_include` = clauses whose effective kind is exclusion, condition or endorsement
  (the kind the model assigned) **union** clauses matching the
  keyword scan (`except`, `excluded`, `not covered`, `unless`, `provided that`, `subject to`,
  `does not apply`, case-insensitive, word-boundary). Scan hits on other kinds (for example a
  coverage clause with an inline exception) are treated as *restriction clauses*.
- Verdict requirements: restriction/exclusion/endorsement clauses need
  `applies | may_apply | does_not_apply`; conditions need `satisfied | not_satisfied | unverified | unknown`.
  Every selected `must_include` clause must receive a verdict; a missing verdict → UNCERTAIN.
- `may_apply` → UNCERTAIN unless another exclusion clearly applies and the decision is NOT_COVERED.
- The selection call sees every clause (R11); `ensure_must_include` was deleted. A condition marked
  `waives_deductible` (or the model's target `deductible_waiver`) never gates coverage (R16).
- UNCERTAIN is first-class in the decision rules: ambiguous wording, partially matching qualifying
  criteria and missing corroborating evidence; a multi-part condition with one part clearly not met
  is `not_satisfied`.

## R10. Conflicts between endorsements/clauses
The decision output lists `conflicts: [{clause_ids, precedence_clause_id}]`. A conflict whose
`precedence_clause_id` is null or not a real clause ID → UNCERTAIN with a note. Precedence is only
accepted when a real clause with a verified quote states it.

## R11. Context selection: one clause-selection call
- **Selector**: `AllClausesSelector` is the only `ClauseSelector`; it returns every stored clause.
  Notes state `Context mode: full (the selected policy clauses were sent to the model)`.
- **No local size guard**: nothing is truncated and no clause is dropped. If Anthropic rejects a request because it
  exceeds the model context limit, the result is UNCERTAIN (`context_mode: oversized`) and the
  request is not retried.
- **Clause selection**: `select_clauses` is ONE call on the decision client with every stored
  clause and the extracted claim facts, items and claimant statement (the full claim text only when
  `dropped_fields` is not empty; no policy header details), returning
  `ClauseSelection {clause_ids, notes}`; an unknown id is an invalid answer. The judgement then
  sees only the selected clauses.
- **Rationale**: FR-027.
- **Production path (documented, not built)**: hybrid retrieval (BM25 plus embeddings merged with
  Reciprocal Rank Fusion, k=60) behind the same `ClauseSelector` interface, with `must_include`
  clauses always kept, then an optional re-ranker and cross-policy search.

## R12. Reasoning with DSPy and two models
- `AnthropicClient(api_key, model, ...)` (stdlib `urllib`): the Messages API. Two instances are
  built, one per model role. Connection failure, timeout or missing model → `ModelUnavailableError`.
- `CoverageReasoner` protocol: `extract_policy(text)`, `extract_claim(text)`,
  `select_clauses(policy, claim)`, `judge(ReasonerInput)`. The default `DspyCoverageReasoner` is the only module importing `dspy`;
  each method is a `dspy.Predict` on its own Signature, run through a `dspy.BaseLM` adapter over
  the respective `ModelClient`. No tools or agents.
- Spike task unchanged: pin DSPy, prove a scripted end-to-end run, review transitive packages.
- Default models: `claude-sonnet-5-5` for both roles; extraction can use a smaller model
  (for example `claude-haiku-5-5`) through `ANTHROPIC_EXTRACT_MODEL`.

## R13. Fixed validate pipeline
```text
1 load claim, policy            -> 404 before any model call
2 ensure_extracted both         -> 503 if model down; UNCERTAIN if still failed
3 eligibility (code)            -> early NOT_COVERED / UNCERTAIN, no model call
4 mechanical conditions (code)  -> verdicts for deadline clauses
5 select_clauses (ONE call)     -> ClauseSelection {clause_ids, notes}; unknown id = invalid answer
6 judge (ONE decision call)     -> ReasonerOutput over only the selected clauses and claim facts
7 verify + compute + decide     -> citations verbatim, clause ids known, verdicts complete, element
                                   check, conflicts, money
```
No clause-review stage, no agent, no read-only tools, no review budgets; the only repeat is the
bounded schema-retry inside each model call. The model never states or computes money.

## R14. Prompt-injection defense (extended)
Layers (a) to (f) unchanged. Extraction prompts also place the document inside a random-delimiter
data block. Verbatim verification proves a value is present in the text, not that it is true, so
extracted holder/period/date drive only eligibility checks that fail safe: ambiguous values give
UNCERTAIN. Injection cases in claims and policies, including one that tries to plant a holder or
period, belong to the evaluation set.

## R15. Document intake (unchanged)
`DocumentReader` for JSON, plain, Markdown, `.docx` (stdlib), `.pdf` (`pypdf`); raw body uploads;
magic-byte checks; DOCX parsing via `zipfile` + `ElementTree` with DOCTYPE rejection.

## R16. Money and PARTIAL computation (unchanged)
`Decimal`; `eligible = claimed - excluded_items`; `covered = min(eligible x proportion, limit)`;
`excluded = claimed - covered`; `payable = max(0, covered - deductible)`. The deductible comes from
the model-named deductible clause or, if none, the policy's `deductible` clause. A satisfied waiver
condition sets deductible 0 and payable = claimed; an unconfirmed waiver keeps the full deductible
and adds the note "Deductible waiver condition(s) <ids> were not shown to be met, so the full
deductible applies." PARTIAL needs excluded items, a limit clause with a single amount, or a covered
proportion; deductible and payable only for COVERED/PARTIAL. Known limit: a claim with two heads
(own damage and third-party liability) is decided as one claim with one claimed amount. Limit, deductible and
proportion are parsed by code from the clause IDs the model names. The model may read amounts in
submitted source text and quote them as evidence; code computes and validates the returned money
values (FR-003a, clarified 2026-12-18).

## R17. HTTP semantics
201 for ingestion (body includes `extraction_status`); `/validate` 200 for all four decisions;
unknown ID 404; invalid input 422; 413/415 for size/type; decision model or extraction model
unreachable during validate → 503 `model_unavailable`.

## R18. CLIs
- `claim-reset (--all | --policies | --claims) [--yes]`.
- `claim-extract [--policies | --claims | --all] [--id ID]`: retries pending/failed extraction,
  prints per-document outcome; exit 3 if the model provider is unreachable.
- `claim-eval`: unchanged plus extraction accuracy and per-stage latency.

## R19. Evaluation additions (SC-011)
Cases carry `expected_extraction` (holder, number, period, claimant, incident date, amount, clause
kinds) and expected exclusion IDs including inline exceptions. Metrics added: extraction field
accuracy and verbatim-drop rate, eligibility outcome accuracy, condition verdict accuracy,
exclusion recall including keyword-scan-only hits. Two-model reporting lists
which model served each role.

## R20. Testing the model boundary
`ScriptedModelClient(role)` per role (`extract`, `decide`), dspy-free. Scenarios: model down at ingestion (stays pending, 201), then up (validate retries to
ready), invalid extraction output (failed), non-verbatim value dropped, eligibility mismatch with
no decision call (assert the decision client received no request), conditions and conflicts,
a model context-limit rejection returning UNCERTAIN.

## R21. Dependency justification (README)
| Package | Reason |
|---------|--------|
| fastapi, uvicorn, pydantic | HTTP, validation, schemas |
| dspy (pinned) | Required reasoning framework, one module |
| pypdf | PDF text extraction |
| pytest, ruff, mypy (dev) | Tests, format/lint, types |

Not added: retrieval (BM25, embeddings, RRF, re-ranker), vector database, `python-multipart`,
`python-docx`, `httpx`, LiteLLM, Docker. No new runtime package is needed for R22 or R23.

## R22. Privacy masking (withdrawn)
Personal-data masking before model calls was considered (role placeholders, mask and restore, optional NER) and is out of scope for this version (FR-028 withdrawn). Documents go to the configured model unchanged. Production path: mask and restore around every hosted call, with NER as an optional extra for names that appear only in free text.

## R23. Exponential backoff for transient model failures (FR-029, SC-013)
- **Where**: `AnthropicClient.complete`, in `reasoning/backoff.py` (stdlib only), so extraction
  and decision calls both get it.
- **Retried (transient)**: connection errors, timeouts, HTTP 429 and 5xx, and an empty reply.
- **Not retried**: HTTP 404 (model not available) fails immediately;
  invalid or malformed model output keeps its separate bounded schema retries with no delay.
- **Schedule**: `delay = min(MODEL_BACKOFF_MAX_SECONDS, MODEL_BACKOFF_BASE_SECONDS * 2^(n-1))`
  for retry `n`, with full jitter (`uniform(0, delay)`); at most `MODEL_TRANSIENT_RETRIES` retries
  after the first attempt. Defaults: base 0.5 s, max 8 s, 3 retries.
- **Exhausted**: raises `ModelUnavailableError`, so ingestion keeps the document `pending` and
  validation returns 503, as before.
- **Testability**: the client takes injectable `sleep` and `rng` callables; tests assert the
  computed delays and attempt counts without waiting.
- **Latency note**: the worst case adds about 3.5 s of waiting per call (0.5 + 1 + 2, before
  jitter) on top of the request timeouts.

## R24. Model provider (FR-030)
- **Provider**: Anthropic only. There is no provider setting. The `ModelClient` protocol stays so a provider can be added.
- **Per-role models**: `ANTHROPIC_EXTRACT_MODEL` and `ANTHROPIC_DECISION_MODEL`, falling back to
  `ANTHROPIC_MODEL`. Extraction uses a small, fast model and the decision a stronger one.
- **Timeout**: `MODEL_TIMEOUT` (seconds, default 300).
- **Client**: `AnthropicClient` uses stdlib `urllib` against the Messages API (key header, API
  version header, the system message sent as the system field, temperature 0, bounded output
  tokens). There is no `seed` and no JSON-mode flag; JSON shape is enforced by the prompt, schema
  validation and the existing bounded retries. No new runtime dependency. If a model rejects
  `temperature`, `top_p` or `top_k` with a 400, the client retries once without it; other 400
  errors show the provider's reason.
- **Context**: Anthropic relies on the selected model's context limit; a request over the limit
  returns UNCERTAIN per FR-027.
- **Failures**: missing or rejected key (401/403) raises `ModelUnavailableError` without retrying,
  so ingestion keeps the document `pending` and validation returns 503 `model_unavailable`.
  429, overload and 5xx use the backoff of R23 and honour `retry-after` when present.
- **Secrets**: the key is read only from the environment, excluded from `repr`, and never logged,
  stored or returned.

## R25. Optional web interface (FR-032)
- **Choice**: Streamlit, as a separate process in `ui/`, installed only through an optional extra
  (`uv sync --extra ui`) and started with `streamlit run ui/app.py`. The service and its tests
  never import it. Streamlit is a heavy dependency, so it is an explicit, documented exception to
  the minimal-dependencies rule, pinned and confined to the optional extra.
- **Why not serve a page from the API**: the API must keep exactly three public routes (FR-017
  and the contract test), and a separate process leaves that untouched.
- **Layout**: three tabs. *Policy* and *Claim*: file upload or pasted text, a submit button, then
  the identifier, extraction status, and extracted fields (clauses with kinds for a policy;
  claimant, dates and amount with its source for a claim). *Validate*: claim and policy
  identifiers chosen from those created in the session (or typed), a validate button, then a
  decision card with the fields of the response, evidence quotes and notes; UNCERTAIN shows a
  clear human-review message. A sidebar holds the API base URL (default `http://localhost:8000`).
- **Client module**: `ui/client.py` holds the HTTP calls with the standard library and does not
  import Streamlit, so it is unit-testable against the real test server. It maps an uploaded file
  to the content type the API expects (JSON text, plain text, Markdown, DOCX, PDF) and sends
  `X-Filename`; pasted text is sent as JSON `{"text": ...}`. Service errors (404, 413, 415, 422,
  503) are turned into short messages that name the problem.
- **No data clearing and no secrets**: there is no reset control, and the UI never handles the
  model key; the service holds it.
- **Tests**: unit tests for `ui/client.py`; Streamlit's `AppTest` smoke tests, skipped when the
  extra is not installed, with the client patched.
