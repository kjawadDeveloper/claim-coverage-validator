# Validation Contract: Sectioned Extraction and Select-then-Judge Validation

> **Superseded note**: This contract once described a clause-review agent with per-clause review
> records and iteration/context limits. That agent was removed; the contract below describes the
> current behaviour. The request and response shape of `POST /validate` did not change.

## Public API

`POST /validate` remains the only coverage-decision endpoint. No agent, tool, review, reset or
document-listing endpoint exists.

### Request

```json
{"policy_id": "pol_example", "claim_id": "clm_example"}
```

Both identifiers refer to existing records. Unknown identifiers return the existing 404 error
(`policy_not_found` or `claim_not_found`) before any model call.

### Processing

1. Load the claim and policy (404 first).
2. Ensure both documents are extracted. A READY policy without the current `extraction_version` is
   re-extracted from its unchanged text. A failed extraction gives an UNCERTAIN decision.
3. Code-only eligibility: holder match, incident date inside the policy period, mechanical
   deadlines. A clear failure is NOT_COVERED, unclear or unknown values are UNCERTAIN; either may
   end the request here with `context_mode` `not_used`.
4. `select_clauses`: one decision-model call returning `ClauseSelection {clause_ids, notes}`. An
   unknown clause id is an invalid answer.
5. `judge`: one decision-model call over only the selected clauses plus the claim facts (incident
   type, third party, police report, alcohol/substances, narrative, items), returning a
   `ReasonerOutput`.
6. Code verifies the answer (citations verbatim, clause ids known, restriction and condition
   verdicts complete, element check, conflicts) and computes the money. The model never states or
   computes money.

### Successful response

`CoverageDecision`; see `src/claim_validator/schemas.py` for the authoritative schema and
[`specs/001-claim-coverage-validator/contracts/openapi.yaml`](../../001-claim-coverage-validator/contracts/openapi.yaml).

- `decision`: `COVERED`, `NOT_COVERED`, `PARTIAL` or `UNCERTAIN`.
- `applicable_coverage`: `[{clause_id, section}]`.
- `applicable_exclusions`: `[{clause_id, verdict}]` with `verdict` `applies` or `may_apply`.
- `deductible`, `covered_amount`, `excluded_amount`, `payable_amount`: computed in code. Deductible
  and payable only for COVERED and PARTIAL; covered and excluded amounts only for PARTIAL.
- `evidence`: `[{source, clause_id, field, quote}]` with `source` `clause`, `policy_field` or
  `claim_field`; every policy quote is verbatim under whitespace-only matching and uses the policy's
  own characters.
- `confidence`: 0 to 1.
- `context_mode`: `full`, `oversized` or `not_used`.
- `notes`: required for UNCERTAIN.

HTTP 200 includes UNCERTAIN.

### Decision rules in code

- UNCERTAIN is first-class: ambiguous wording, partly matching qualifying criteria and missing
  corroborating evidence.
- A multi-part condition with one part clearly not met is `not_satisfied`.
- A condition marked `waives_deductible` (or given the target `deductible_waiver`) never gates
  coverage. The deductible comes from the clause the model names or, if none, the policy's
  `deductible` clause. A satisfied waiver gives deductible 0 and payable equal to the claimed
  amount; an unconfirmed waiver keeps the full deductible and adds the note "Deductible waiver
  condition(s) <ids> were not shown to be met, so the full deductible applies."
- PARTIAL needs excluded items, a limit clause with a single amount, or a covered proportion.
- An exclusion or a failed coverage condition remains enforceable.

### Error and fail-safe behavior

| Condition | Response |
|---|---|
| Unknown policy or claim | 404 `policy_not_found` / `claim_not_found`; no model call |
| Invalid request | 422 `invalid_input` |
| Configured provider unavailable | 503 `model_unavailable`; no decision |
| Policy or claim extraction `failed` | HTTP 200 UNCERTAIN, notes name the failed extraction |
| Invalid model output (unknown clause id, unverifiable citation, incomplete verdicts) | HTTP 200 UNCERTAIN, notes |
| Model context limit exceeded | HTTP 200 UNCERTAIN, `context_mode` `oversized`; text is never truncated |
| Confident model result without verified evidence | Downgraded to UNCERTAIN, notes |

Known limits: the coverage block is one clause, so a liability limit inside it is not applied
unless a limit clause states one amount; a claim with two heads (own damage and third-party
liability) is decided as one claim with one claimed amount.

## Policy ingestion compatibility

`POST /policies` keeps the store-first lifecycle and status codes. Its response carries
`extraction_note` (this replaces `segmentation_note`) and `clauses` whose items keep `clause_id`,
`label`, `section`, `kind` and `text`. The original text is not rewritten. If the sections cannot
be verified after bounded retries, extraction is `failed` with an `extraction failed:` error and no
unverified clauses. Text outside the fixed sections (definitions, claims procedure) is not stored.

## Paid calls and privacy

The default automated tests use only invented documents and scripted clients; scripted results do
not measure model quality. `claim-eval` evaluates an actual model; a potentially paid hosted run
needs manual human initiation, a charge warning and a typed `yes` before any paid call, and
declined, absent or non-interactive confirmation aborts. AI coding agents MUST NOT start paid
evaluations. Local-model evaluations need no confirmation. Policy and claim text are untrusted data
and cannot change instructions or the response schema.
