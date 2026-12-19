# Data Model: Local Document Debug Logging

No persistent storage model changes. The following are transient event fields used only when sensitive diagnostics are enabled.

## DocumentDiagnostic

| Field | Constraints and meaning |
| --- | --- |
| `event` | Required event name from `contracts/document-debug-events.md`. |
| `entity` | Required `policy`, `claim` or `validation`. |
| `document_id` | Required corresponding generated document identifier (the claim ID for `validation`). |
| `attempt` | Positive integer for a DSPy model extraction attempt; absent for service-only events. |
| `status` | `pending`, `ready`, `failed`, or `unavailable` when a status is reported. |
| `data` | Optional JSON-compatible submitted, extracted, stored, selected or decided data appropriate to the stage; sensitive. |

## Extraction payloads

`extraction_proposed` and `extraction_returned` carry the model's sectioned dump as is: `PolicyExtraction` (identification, policyholder, insured_risk, financial_terms, coverage, exclusions, special_conditions, extraction_notes) or `ClaimExtraction` (identification, incident, narrative, damage, claimant_statement). Values the code later drops as unverifiable, or text that fails verification, are therefore visible by comparing these payloads with the stored `document_stored` data (clauses, dropped fields noted in `extraction_note`).

## Lifecycle

A successful pending insert precedes `document_submitted` and a pending `document_stored` event. Each model extraction attempt may emit `extraction_proposed`. Returned structured output may emit `extraction_returned`, followed by a ready or failed `document_stored` event only after the corresponding update succeeds. Unavailable models retain the existing pending behavior and can emit an `extraction_status` event; no new storage transition is implied. Retries reuse the document ID and establish a fresh diagnostic context.

A validation request opens its own context (`entity` = `validation`) and emits `validation_started`, the stage events listed in the contract, and `validation_returned`. Extraction triggered inside a validation emits its ingestion events under the policy or claim context.
