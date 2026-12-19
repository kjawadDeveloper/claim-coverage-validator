# Research: Local Document Debug Logging

## Switch and privacy

**Decision**: Add a separate, default-off `CLAIM_DEBUG_DOCUMENTS` setting; emit sensitive records only when explicitly enabled. Keep existing operational logs independent.

**Rationale**: The user needs real submitted and extracted values locally, while the existing JSON logging convention avoids document text. The switch is captured per service instance and scoped per document, avoiding a process-wide mutable diagnostic flag.

**Alternatives considered**: General DEBUG level risks accidental disclosure; metadata-only logging cannot show missing source text. Automatic redaction would make exact-content comparison unreliable and is not part of this request.

## Policy extraction diagnostics

**Decision**: Log the model's sectioned `PolicyExtraction` or `ClaimExtraction` dump for each attempt (`extraction_proposed`) and for the returned result (`extraction_returned`), including rejected attempts, and log the stored document after the write.

**Rationale**: The model copies key parts into fixed sections and code verifies every value against the unchanged text. Comparing the proposed dump with the stored clauses shows which values were dropped or which text failed verification, without a separate gap analysis. Validation events (`policy_clauses`, `clauses_selected`, `reasoner_input`, `judge_returned`, `validation_returned`) show what the decision was based on.

**Alternatives considered**: Logging only the final stored document hides rejected attempts. A diagnostic span/gap analysis (superseded: it existed for the old whole-policy segmentation) no longer applies, since text outside the fixed sections is intentionally not stored.

## Lifecycle and correlation

**Decision**: Scope diagnostic context with `contextvars` around each service extraction, including retries, and log persisted data after the existing write returns successfully.

**Rationale**: DSPy validates each attempt before returning to ingestion, so service-only logging misses rejected outputs. Context-local metadata correlates attempts with document IDs without changing the `CoverageReasoner` protocol and isolates concurrent requests.

**Alternatives considered**: Global mutable context is unsafe for concurrent documents. Logging only a final result loses rejected attempts. Extra database read-back would change failure behavior and is unnecessary to describe the object written.

## Sensitive content limitations

Document or model data can itself include credentials, identifiers or other personal information. The application must not deliberately add provider credentials or configuration to events, and documentation must explicitly warn that opt-in logs can persist and expose source content. Avoid raw exception messages and provider requests.
