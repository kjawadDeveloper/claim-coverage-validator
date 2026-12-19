# CLI Contracts (local only, not part of the public API)

## `claim-reset`
```text
claim-reset (--all | --policies | --claims) [--yes]
```
- Exactly one scope option. Without `--yes`, prints what will be removed and asks `Proceed? [y/N]`;
  anything but `y` exits 1 and removes nothing.
- Prints counts removed, e.g. `Removed 3 policies, 5 claims`. Rows are counted with SQL, so data stored in an old format can still be counted and removed.
- Exit 0 success, 1 abort, 2 usage error.

## `claim-extract`
```text
claim-extract [--policies | --claims | --all] [--id ID]
```
- Retries extraction for documents with `extraction_status` `pending` or `failed` (default `--all`;
  `--id` limits to one document). Uses the extraction model.
- Prints one line per document with the new status, dropped fields and any error; prints totals.
- Exit 0 when run completes (individual failures are reported, not fatal); exit 3 if the model provider is
  unreachable (documents stay `pending`).
- Local only; never exposed through the REST API.

## `claim-eval`
```text
claim-eval [--cases evals/cases] [--policies DIR] [--runs 3] [--out reports]
```
- Runs labelled invented cases `--runs` times through the real pipeline and DSPy reasoner using the
  configured extraction and decision models.
- Writes `reports/eval-<UTC timestamp>.json` and `.md`: decision accuracy, UNCERTAIN
  precision/recall, citation validity, clause match, exclusion recall and match (including inline
  exceptions found only by the keyword scan), extraction field accuracy and verbatim-drop rate,
  eligibility accuracy, condition verdict accuracy, invariant violations, run-to-run consistency,
  injection-twin agreement, per-stage latency p50/p95, and the model names
  per role.
- Exit 0 when the run completes; exit 3 if the model provider is unreachable. Every run is a paid Anthropic run and needs a typed `yes`.
- Real samples are never in the default `evals/cases`. A clearly labelled real-sample set lives in `evals/car/` (3 cases for the sample motor policy), run with `claim-eval --cases evals/car/cases --policies evals/car/policies`.

## Environment variables
| Name | Default | Purpose |
|------|---------|---------|
| `CLAIM_DB_PATH` | `./data/claims.db` | SQLite file |
| `MODEL_MAX_RETRIES` | `2` | Bounded retries on invalid model output |
| `ANTHROPIC_API_KEY` | unset | API key for Anthropic; read from the environment only, never stored or logged |
| `ANTHROPIC_MODEL` | provider default | Fallback model for both roles |
| `ANTHROPIC_EXTRACT_MODEL` | `ANTHROPIC_MODEL` | Small, fast extraction model |
| `ANTHROPIC_DECISION_MODEL` | `ANTHROPIC_MODEL` | Stronger decision model |
| `MODEL_TRANSIENT_RETRIES` | `3` | Retries after a transient model failure (exponential backoff) |
| `MODEL_BACKOFF_BASE_SECONDS` | `0.5` | First backoff delay; doubles on each retry |
| `MODEL_BACKOFF_MAX_SECONDS` | `8` | Cap for a single backoff delay (full jitter applied) |
| `MODEL_TIMEOUT` | `300` | Per-request model timeout in seconds |
