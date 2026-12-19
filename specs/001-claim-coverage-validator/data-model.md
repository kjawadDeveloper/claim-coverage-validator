# Data Model: Claim Coverage Validator

## Policy
- `policy_id` (string, `pol_<uuid4 hex>`)
- `name` (optional string, ≤ 200 chars)
- `text` (string, 1–200,000 chars; DocumentReader output, stored unchanged; source for all citations)
- `source_format` (enum: `json`, `plain`, `markdown`, `docx`, `pdf`)
- `filename` (optional string, from `X-Filename`)
- `extraction_status` (enum: `pending`, `ready`, `failed`; inserted as `pending`)
- `extraction_error` (optional string; set only when `failed`)
- `insurer`, `policy_type`, `coverage_type` (optional strings; verbatim substrings of `text`, else dropped)
- `holder`, `holder_date_of_birth`, `holder_address` (optional strings; verbatim substrings of `text`, else dropped)
- `policy_number` (optional string; verbatim substring of `text`, else dropped)
- `period_text` (optional string; verbatim substring of `text`, else dropped)
- `period_start`, `period_end` (optional ISO dates; normalized in code from `period_text`; both set or both null; start ≤ end)
- `risk_description`, `risk_identifier` (optional strings; the insured risk, verbatim)
- `premium_text`, `deductible_text` (optional strings; verbatim financial terms)
- `dropped_fields` (list of field names whose extracted values were not verbatim)
- `extraction_note` (optional string; the model's extraction notes; replaces the old `segmentation_note`)
- `extraction_version` (optional int; `CURRENT_EXTRACTION_VERSION = 1`; a `ready` policy without it is re-extracted; replaces `segmentation_version`)
- `clauses` (list of Clause; empty until extraction is `ready`, then at least one; clause ids unique)
- `created_at`, `extracted_at` (UTC timestamps)

Validation (structure only): non-blank, size limits, no control characters (category Cc except
tab/LF/CR) or bidi overrides. Stored unchanged and never sanitized, so quotes match. Original bytes
are not stored.

## Clause
Built from the verified policy sections (research R5); the text is the policy's own slice.
- `clause_id` (string, unique within the policy, non-blank): `coverage` (the whole insuring-agreement block), `deductible` (from `financial_terms.deductible`), an exclusion's own id (`Article 5.1`, or `E1`, `E2`...) or a special condition's own id (or `S1`, `S2`...)
- `label` (optional string; the clause's own number or label)
- `section` (string, may be empty)
- `kind` (enum: `coverage`, `deductible`, `exclusion`, `condition`, plus `endorsement`, `limit`, `definition`, `other` kept in the enum)
- `effect` (optional, conditions only: `limits_coverage` | `waives_deductible` | `modifies_payment` | `other`)
- `keyword_flag` (boolean; set by code when the restriction keyword scan matches the clause text)
- `must_include` (boolean, derived: `kind` in exclusion/condition/endorsement or `keyword_flag`)
- `text` (string, the policy's own slice: an exact substring of the policy text, never the model's string)

Text outside the fixed sections (definitions, claims procedure) is not stored as clauses.

## Claim
- `claim_id` (string, `clm_<uuid4 hex>`)
- `text` (string, 1–50,000 chars; stored unchanged)
- `source_format`, `filename` (as for Policy)
- `extraction_status`, `extraction_error`, `dropped_fields`, `extracted_at` (as for Policy)
- `claimant`, `insurer_document`, `claim_number`, `policy_number` (optional strings; verbatim substrings of `text`, else dropped)
- `incident_type`, `narrative`, `third_party`, `police_report`, `alcohol_substances` (optional strings; verbatim)
- `claimant_statement` (optional string; unverified, never used as evidence)
- `incident_date_text` (optional string; verbatim) and `incident_date` (optional ISO date; code-normalized)
- `reported_date_text` (optional string; verbatim) and `reported_date` (optional ISO date; code-normalized)
- `claimed_amount` (Decimal or null)
- `amount_source` (enum: `submitted`, `labelled_field`, `extracted`, `single_figure`, `not_found`, `conflicting_figures`, `unparseable`)
- `items` (list of ClaimItem, possibly empty)
- `created_at`

Validation: a submitted `claimed_amount`, if present, is > 0 and ≤ 1e9 with ≤ 2 decimals.

### ClaimItem
- `index` (int, 0-based), `description` (string; verbatim substring of the claim text), `amount` (Decimal or null; code-normalized from verbatim amount text)

## Extraction outputs (model JSON, schema-validated, unknown fields rejected)
- **PolicyExtraction**: `identification` {insurer, policy_type, policy_number, coverage_type, period}, `policyholder` {name, date_of_birth, address}, `insured_risk` {description, identifier}, `financial_terms` {premium, deductible}, `coverage` (one verbatim block), `exclusions` (list of `{clause_id, text}`), `special_conditions` (list of `{clause_id, text, effect}`), `extraction_notes`. Verified by `verification/policy_sections.py` (research R5); unverifiable header values are dropped, unverifiable coverage/exclusion/condition text (or none) is retried and then fails extraction with `extraction failed:` (`ExtractionVerificationError`).
- **ClaimExtraction**: `identification` {insurer_document, claim_number, policy_number, policy_holder}, `incident` {incident_date, incident_type, reported_date}, `narrative`, `damage` {estimated_damage, items[{description, amount}], third_party, police_report, alcohol_substances}, `claimant_statement`. Same verification (verbatim or dropped); dates and money parsed by code.
- No normalized dates or numbers appear in these schemas; code produces them.
- Matching a model-extracted value to the text ignores whitespace differences only (research R6b). The value stored in `Policy.holder`, `Policy.policy_number` and the other policy header fields, `Policy.period_text`, `Claim.claimant`, `Claim.incident_date_text`, `Claim.reported_date_text` and `ClaimItem.description` is always the exact slice of the stored text, never the model's string.

## ReasonerInput (decision call)
- `claim_text`, `claimant_statement`, `claim_items` (index + description, no amounts), `claimant`, `incident_date_text`, `incident_type`, `narrative`, `third_party`, `police_report`, `alcohol_substances`
- `clauses` (list of `{clause_id, kind, effect, text}`; only the clauses chosen by `select_clauses`), `restriction_ids` (every selected `must_include` clause that is not a condition), `condition_ids`
- `code_condition_verdicts` (clause_id → verdict computed by code, shown to the model as facts)
- `context_mode` (`full`) is recorded in notes, not shown as an instruction.

## ReasonerOutput (decision JSON, schema-validated, unknown fields rejected)
- `decision` (COVERED | NOT_COVERED | PARTIAL | UNCERTAIN)
- `coverage_clause_ids` (list of clause IDs)
- `restriction_verdicts` (list of `{clause_id, verdict: applies | may_apply | does_not_apply}`; one per `restriction_ids` entry)
- `condition_verdicts` (list of `{clause_id, verdict: satisfied | not_satisfied | unverified | unknown, target}`; `target` may be `deductible_waiver`, which never gates coverage; one per `condition_ids` entry; `unverified` = routine condition the claim is silent about, `unknown` = central to the loss and missing a fact)
- `conflicts` (list of `{clause_ids, precedence_clause_id}`; `precedence_clause_id` is a clause ID or null)
- `excluded_item_indexes` (list of ints)
- `limit_clause_id`, `deductible_clause_id`, `proportion_clause_id` (optional clause IDs)
- `evidence` (list of `{clause_id, quote}`)
- `confidence` (float 0.0–1.0)
- `notes` (string)

The schema contains no monetary fields.

## CoverageDecision (HTTP response of `/validate`)
- `decision` (enum)
- `applicable_coverage` (list of `{clause_id, section}`)
- `applicable_exclusions` (list of `{clause_id, verdict}`; `applies` or `may_apply` only)
- `deductible` (Decimal or null; only for COVERED/PARTIAL)
- `covered_amount`, `excluded_amount` (Decimal or null; only for PARTIAL; sum = claimed amount)
- `payable_amount` (Decimal or null; COVERED/PARTIAL)
- `evidence` (list of `{source: clause | policy_field | claim_field, clause_id|null, field|null, quote}`; every quote verified against the stored text it points to by a whitespace-insensitive match (research R6b), and the returned `quote` is the exact slice of the stored text)
- `confidence` (float 0.0–1.0)
- `context_mode` (`full` | `oversized` | `not_used`; `oversized` when Anthropic rejected the request for exceeding the model context limit; `not_used` when eligibility decided without a model call)
- `notes` (string; non-empty when UNCERTAIN, downgraded, or decided by eligibility)

## Clause selection
- `ClauseSelection {clause_ids, notes}` is the answer of `select_clauses`, one call on the decision client; an unknown id is an invalid answer. The judgement receives only the selected clauses.
- `ClauseSelector.select(policy, claim) -> SelectionResult{clauses, mode, notes}` returns every stored clause (`AllClausesSelector`, mode `full`); there is no local size guard.
- Removed: the clause-review stage (`ClauseReview`, `VerifiedClauseReview`, read-only tools, review budgets) and `ensure_must_include`. Retrieval is not built.

## InjectionSignal
`{source: claim|policy, phrase}`; adds a note and caps confidence; never changes a decision.

## State transitions
- Document: `pending` → `ready` | `failed`; `pending` or `failed` → retried at validation or by `claim-extract`; `ready` is terminal unless the policy lacks `extraction_version` (older format), in which case it is re-extracted.
- Validation results are computed on demand and not stored.

## Decision invariants (enforced in code)
1. Deductible and payable only for COVERED/PARTIAL; covered/excluded only for PARTIAL.
2. COVERED/NOT_COVERED/PARTIAL need ≥ 1 verified evidence item; otherwise UNCERTAIN.
3. Every selected `must_include` clause has a verdict; any missing → UNCERTAIN.
4. Any `may_apply` → UNCERTAIN (unless another exclusion `applies` and the decision is NOT_COVERED).
5. Any condition `not_satisfied` → NOT_COVERED (condition quoted); any `unknown` → UNCERTAIN. A code-computed condition verdict overrides the model's.
6. A conflict with null or invalid `precedence_clause_id` → UNCERTAIN.
7. COVERED requires no `applies` restriction; NOT_COVERED needs either an `applies` restriction, a failed condition, a failed eligibility check, or an evidenced absence of coverage (verified coverage-scope quote); otherwise UNCERTAIN.
8. PARTIAL requires excluded items, a limit clause with a single amount, or a covered proportion, and a code-computable split (`0 < covered < claimed`, amounts sum); otherwise UNCERTAIN.
8a. The deductible comes from the model-named deductible clause or else the policy's `deductible` clause. A satisfied waiver condition (effect `waives_deductible` or target `deductible_waiver`) gives deductible 0 and payable = claimed; an unconfirmed waiver keeps the full deductible and adds the note "Deductible waiver condition(s) <ids> were not shown to be met, so the full deductible applies." A multi-part condition with one part clearly not met is `not_satisfied`.
9. Eligibility: clear holder mismatch or incident date outside the period → NOT_COVERED; unclear or unknown → UNCERTAIN; both decided without a model call.
10. Confidence clamped to [0, 1]; downgrades cap at 0.3; injection signals cap at 0.7.
11. Invalid output after bounded retries → UNCERTAIN. Unreachable model → no decision (503).

## Error response
`{ "error": { "code", "message", "details" } }`; codes: `policy_not_found`, `claim_not_found`, `invalid_input`, `unsupported_media_type`, `payload_too_large`, `model_unavailable`.
