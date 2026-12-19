# Contract: Local Document Diagnostic Events

These are local structured log records, not a public API. The switch `CLAIM_DEBUG_DOCUMENTS` is disabled by default; records below are emitted only when it is enabled. Every event includes `event`, `level`, `logger`, `entity` and `document_id`. `entity` is `policy` or `claim` for ingestion events and `validation` for validation events (then `document_id` is the claim ID).

## Ingestion events (`entity` = `policy` or `claim`)

| Event | Stage-specific fields | Emission condition |
| --- | --- | --- |
| `document_submitted` | `data`: `{text, source_format}` | After successful initial pending storage. |
| `extraction_proposed` | `attempt`, `data`: the model's `PolicyExtraction` or `ClaimExtraction` dump (sectioned: identification, policyholder, insured_risk, financial_terms, coverage, exclusions, special_conditions, extraction_notes for policies; identification, incident, narrative, damage, claimant_statement for claims) | After a structured DSPy model answer and before its verification check, even if subsequently rejected. |
| `extraction_returned` | `data`: the same sectioned extraction dump returned by any reasoner | After the reasoner returns, before source verification and storage. |
| `document_stored` | `status`, `data`: JSON-compatible policy or claim passed to the repository, with nonempty `extraction_error` redacted | Only after a successful insert or update. |
| `extraction_status` | `status`: `failed` or `unavailable` | When extraction fails (including `extraction failed:` verification errors) or is unavailable; do not include raw exception text. |

## Validation events (`entity` = `validation`, `document_id` = claim ID)

| Event | Stage-specific fields | Emission condition |
| --- | --- | --- |
| `validation_started` | `claim_id`, `policy_id` | Start of a validation request, after the debug context is opened. |
| `policy_clauses` | `data`: list of `{clause_id, kind, text}` for the stored policy clauses | After both documents are extracted successfully. |
| `eligibility_decided` | `data`: the early `CoverageDecision` | Only when the code-only eligibility check ends the validation. |
| `code_condition_verdicts` | `data`: map of clause ID to mechanical verdict | After eligibility passes. |
| `clauses_selected` | `clause_ids`: ids returned by the single `select_clauses` model call | After the selection call. |
| `reasoner_input` | `mode`, `restriction_ids`, `condition_ids`, `clause_ids` (the selected clauses sent to the judge) | Before the single `judge` call. |
| `judge_returned` | `data`: the model's `ReasonerOutput` dump | After the judge call. |
| `element_check_applied` | `data`: the `ReasonerOutput` after the code element check | Only when the element check changed the output. |
| `reasoning_failed` | `reason`: `model context limit exceeded` or the invalid-output message | When selection or judging fails. |
| `injection_signals` | `count` | After a successful judge call. |
| `validation_returned` | `data`: the final `CoverageDecision` | End of every validation request. |

Do not serialize sensitive event payloads when disabled. Do not include provider credentials, request headers, raw provider messages, configuration objects or raw provider errors. Any source text and model-provided values can themselves contain secrets or personal data; the operator must use safe local input and handle output accordingly. A logging failure must not change service behavior.

The former segmentation-description payload (matched spans, gaps, coverage) and clause-review events no longer exist; the model no longer segments the whole policy and there is no clause-review stage.
