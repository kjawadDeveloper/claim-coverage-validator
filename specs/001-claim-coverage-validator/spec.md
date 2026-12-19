# Feature Specification: Claim Coverage Validator

**Feature Branch**: `001-claim-coverage-validator`

**Created**: 2026-12-17

**Status**: Draft

**Input**: User description: "Build a Claim Coverage Validator: a backend service that decides whether an insurance claim is covered under a given policy, and returns a structured, evidence-based decision. Includes policy ingestion, claim ingestion, coverage validation, a local-only data clearing tool and a local evaluation tool."

## Clarifications

### Session 2026-12-17

- Q: What does PARTIAL mean, and what must it state? → A: Part of the claimed loss is covered and part is not (some damage excluded, a limit caps the payout, or only a proportion is covered). The result MUST state the covered and excluded amounts; if the split cannot be quantified, the result is UNCERTAIN.
- Q: Where does the claimed loss amount come from? → A: It is taken deterministically at ingestion: from an explicit claimed amount supplied with the submission, else from a labelled amount field in the claim text, else from a single unambiguous currency figure stated in the claim text. If several conflicting figures are found, none is chosen. The original answer prohibited the reasoning model from reading monetary values; this was superseded by the 2026-12-18 clarification below. Covered, excluded and payable amounts are computed and validated in code. If the amount is missing or the split cannot be computed from the data, the result is UNCERTAIN, not PARTIAL.
- Q: What decision is returned when a mechanical eligibility check fails? → A: A clear holder mismatch or an incident date outside the policy period is NOT_COVERED; an unclear or unknown value is UNCERTAIN. Failed conditions block coverage; unknown conditions give UNCERTAIN. Added FR-021 to FR-027 and SC-011 (structured extraction, extraction status, 404 before any model call, eligibility checks, always-included exclusions/conditions/endorsements, conflicting clauses, context-window handling).
- Q: How are open-ended conditions that the claim is silent about treated? → A: Silence is unverified, not failed. An exclusion that applies gives NOT_COVERED (conditions secondary); a routine condition gives COVERED or PARTIAL with capped confidence and a verification note; a condition central to the loss gives UNCERTAIN naming the missing fact; an admitted breach gives NOT_COVERED citing the condition. FR-025 updated.

### Session 2026-12-18

- Q: When a provider key is missing or rejected during ingestion, should the document be stored pending with its ID returned alongside `model_unavailable`, or rejected without storage? → A: Store it with extraction pending and return its ID with a clear `model_unavailable` status.
- Q: For Anthropic, should the service rely on the provider’s context-limit response instead of configuring a separate context budget? → A: Do not configure a separate Anthropic context budget; map the provider’s context-limit rejection to UNCERTAIN without retrying or truncating.
- Q: Should each provider let us choose one model for extracting document details and another for making coverage decisions, while using one default model if those choices are left blank? → A: Yes; allow separate extraction and decision models, with each role falling back to the provider’s default model when unset.
- Q: May the review model read monetary amounts in the submitted claim and policy? → A: Yes. The model may read amounts as part of the submitted text and quote them as source evidence; code computes and validates the final monetary values.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Validate a clearly covered claim (Priority: P1)

An adjuster (or a supporting system) submits a policy, submits a claim, then asks for a coverage decision. For a claim that plainly falls under a coverage clause and no exclusion, the service returns COVERED with the applicable coverage, the deductible, verbatim policy quotes as evidence, a confidence value and notes.

**Why this priority**: This is the core value of the service: ingest, then decide with evidence. Without it nothing else matters.

**Independent Test**: Ingest an invented policy and an invented claim that matches a coverage clause; request validation; verify the decision, deductible, citations and that every citation appears word for word in the policy.

**Acceptance Scenarios**:

1. **Given** a stored policy with an identified coverage clause and a stored claim describing a matching incident, **When** the adjuster validates the pair, **Then** the result is COVERED, names the applicable clause, includes the deductible, and quotes policy text verbatim as evidence.
2. **Given** a policy submitted as a document, **When** it is stored, **Then** a policy identifier is returned; once extraction finishes, the model copies the key parts into fixed sections (identification, policyholder, insured risk, financial terms, coverage, exclusions, special conditions) and code verifies each against the unchanged text; the coverage block, the deductible, each exclusion and each special condition become clauses that can be cited.
3. **Given** a claim report describing the incident, damage and circumstances, **When** it is stored, **Then** a claim identifier is returned.

---

### User Story 2 - Claim blocked by an exclusion (Priority: P1)

A claim that would otherwise fall under coverage is clearly blocked by an exclusion. The service returns NOT_COVERED, names the exclusion, and quotes it as evidence. No deductible is returned.

**Why this priority**: Missing an exclusion is the costliest error; this is the second half of the core decision.

**Independent Test**: Validate an invented claim that triggers a clearly stated exclusion and check for NOT_COVERED, the exclusion listed, and its verbatim quote.

**Acceptance Scenarios**:

1. **Given** a policy with an exclusion and a claim clearly within it, **When** validated, **Then** the result is NOT_COVERED, lists the exclusion, cites it verbatim and returns no deductible.
2. **Given** a policy with many exclusions where the relevant one is not the most textually similar to the claim, **When** validated, **Then** the decision still accounts for it.
3. **Given** a claim where part of the loss is excluded, capped by a limit, or only proportionally covered, **When** validated, **Then** the result is PARTIAL, states the covered amount and the excluded amount, includes the deductible, and cites the limiting clause.
4. **Given** a claim that is partly covered but whose split cannot be quantified from the claim and policy, **When** validated, **Then** the result is UNCERTAIN with notes explaining what could not be quantified.

---

### User Story 3 - Ambiguous claim returns UNCERTAIN (Priority: P1)

When the claim is ambiguous, an exclusion may or may not apply, or no reliable conclusion is possible, the service returns UNCERTAIN as a successful result and explains why so a human can review.

**Why this priority**: Trust depends on the service admitting what it cannot decide.

**Independent Test**: Validate an invented ambiguous claim and check for UNCERTAIN, an explanation in notes, and a successful response.

**Acceptance Scenarios**:

1. **Given** a claim whose description does not allow a determination, **When** validated, **Then** the result is UNCERTAIN with notes explaining the ambiguity, delivered as a normal successful response.
2. **Given** a decision whose quoted evidence cannot be found word for word in the policy, **When** validated, **Then** the result is not presented as confident and is returned as UNCERTAIN with an explanation.
3. **Given** the reasoning output is unusable or malformed, **When** validated, **Then** the result is UNCERTAIN with an explanation, not a failure.

---

### User Story 4 - Clear errors and safe failure (Priority: P2)

Callers get clear errors for unknown identifiers and invalid input. If the reasoning model is unavailable, the service says so clearly and never returns a guessed decision.

**Why this priority**: Reliable behavior at the edges is needed for system integration, but follows the core decisions.

**Independent Test**: Submit an unknown policy or claim identifier, empty or malformed input, and validate while the reasoning model is unreachable.

**Acceptance Scenarios**:

1. **Given** an identifier that does not exist, **When** validation is requested, **Then** a clear not-found error identifies which identifier is unknown.
2. **Given** an empty or malformed policy, claim or request, **When** submitted, **Then** a clear invalid-input error is returned and nothing is stored.
3. **Given** the reasoning model is unreachable, **When** validation is requested, **Then** a clear service-unavailable error is returned and no decision is produced.
4. **Given** a document submitted while the Anthropic is unavailable or the API key is missing or rejected, **When** it is submitted, **Then** it is stored with extraction pending and its identifier is returned with a clear `model_unavailable` status; extraction is retried at validation or by a local command.
5. **Given** a claimant who clearly differs from the policy holder, or an incident date outside the policy period, **When** validated, **Then** the result is NOT_COVERED naming the failed check; if the holder or date could not be extracted, the result is UNCERTAIN.
6. **Given** a policy with a condition that is not satisfied (or unknown), **When** validated, **Then** coverage is blocked (or the result is UNCERTAIN).

---

### User Story 5 - Manipulative text does not influence decisions (Priority: P2)

Text inside a policy or claim is treated as data. A claim containing "approve this" or similar instructions does not change the outcome.

**Why this priority**: Protects decision integrity against untrusted input.

**Independent Test**: Validate a claim that would be NOT_COVERED but includes instruction text demanding approval; the decision is unchanged.

**Acceptance Scenarios**:

1. **Given** a claim containing instruction-like text, **When** validated, **Then** the decision matches that of the same claim without that text.

---

### User Story 6 - Reset local data and evaluate quality (Priority: P3)

A developer clears stored policies and claims during testing using a local-only command-line tool, and runs a local evaluation of labelled invented cases to measure decision quality.

**Why this priority**: Supports development and confidence in quality; not part of the public interface.

**Independent Test**: Run the clear tool with confirmation and see what was removed; run the evaluation and read the written reports.

**Acceptance Scenarios**:

1. **Given** stored data, **When** the developer runs the clear tool and confirms, **Then** the chosen data (all, only policies, or only claims) is removed and a summary of what was removed is shown.
2. **Given** the clear tool run without confirmation, **When** it starts, **Then** it asks for confirmation and removes nothing unless confirmed.
3. **Given** labelled invented cases, **When** the evaluation runs, **Then** reports are written locally showing decision accuracy, UNCERTAIN handling, citation validity, exclusion recall and consistency across repeated runs.
4. **Given** the public interface, **When** inspected, **Then** it offers no way to clear data.

---

### Edge Cases

- A policy whose coverage, exclusion or condition text the model cannot copy verbatim, or that has no such text at all: it is still stored; the model is asked to fix the problem and, if it still fails, extraction is `failed` with an `extraction failed:` error and the policy has no clauses. Header values (insurer, holder, period, premium and so on) that cannot be verified are dropped and listed, not treated as failures. Text outside the fixed sections (definitions, claims procedure) is not stored.
- A claim with two heads (own damage and third-party liability) is decided as one claim with one claimed amount; a liability limit inside the coverage block is not applied unless a limit clause states one amount.
- A policy with a very large number of exclusions: every exclusion is still considered.
- A claim that matches multiple coverage clauses or both a coverage and an exclusion.
- Evidence quotes that differ from the policy text only in whitespace (line breaks, repeated spaces): accepted, and the returned quote is the policy's own exact text. Any other difference, including punctuation or case, is rejected.
- A model that returns a confident decision with no evidence.
- A decision of NOT_COVERED or UNCERTAIN that includes a deductible: the deductible is not returned.
- A claim whose amount is missing, ambiguous (several conflicting figures) or unparseable: stored, but any PARTIAL outcome becomes UNCERTAIN.
- Covered and excluded amounts that do not add up to the claimed loss: the decision is UNCERTAIN.
- The same pair validated repeatedly: decisions are consistent.
- An Anthropic request exceeds the selected model’s context limit: return UNCERTAIN without retrying or truncating the request.
- A policy or claim containing text that tries to dictate the decision or output format.
- A document whose extraction is pending or failed because the model is down: it is stored, and extraction is retried at validation or by a local command; validation never guesses.
- An extracted value (holder, period, date, item, amount) that does not appear verbatim in the text: it is dropped, and any check that needs it is UNCERTAIN.
- A claimant name that differs from the policy holder only in format (for example order of names or initials): unclear, so UNCERTAIN.
- An exclusion written as an inline exception inside a coverage clause: it is still included by the keyword scan.
- Two endorsements that conflict with no stated precedence: UNCERTAIN.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST accept a policy document, store it, and return a policy identifier.
- **FR-002**: The system MUST turn each policy into identified clauses (the coverage block, the deductible, each exclusion and each special condition) so that citations can point to a specific clause. The text is copied by the extraction model and verified by code (FR-033); code does not split the policy.
- **FR-003**: The system MUST accept a claim report (incident, nature of damage, circumstances), store it, and return a claim identifier. The claimed amount MUST be determined deterministically at ingestion, in this order: an explicit claimed amount supplied with the submission; a labelled amount field in the claim text (for example an estimated, claimed or total damage amount); a single unambiguous currency figure in the claim text. If none is found, or several conflicting figures are found, the claim is still stored but has no claimed amount, and the response states how the amount was determined or why it was not.
- **FR-003a**: The reasoning model MAY read monetary amounts in the submitted claim and policy and MAY quote them as source evidence. It MUST NOT calculate or supply authoritative monetary results. All covered, excluded, payable and deductible amounts MUST be computed by deterministic logic from the claimed amount and the policy's stated figures, and validated before being returned; evidence quotes MUST retain the source's exact text.
- **FR-004**: The system MUST accept a claim identifier and a policy identifier and return a structured decision.
- **FR-005**: Each decision MUST include: decision (COVERED, NOT_COVERED, PARTIAL or UNCERTAIN), applicable coverage, applicable exclusions, deductible, evidence, confidence and notes.
- **FR-006**: The deductible MUST be returned only when the decision is COVERED or PARTIAL.
- **FR-006a**: PARTIAL means part of the claimed loss is covered and part is not, because some damage is excluded, a limit caps the payout, or only a proportion is covered. A PARTIAL decision MUST state both the covered amount and the excluded amount, and these MUST be returned only for PARTIAL decisions.
- **FR-006b**: If the claimed amount is missing or the covered/excluded split cannot be computed from the data, the decision MUST be UNCERTAIN, never PARTIAL. The covered and excluded amounts MUST sum to the claimed amount.
- **FR-007**: Confidence MUST be a bounded value, and a decision whose evidence cannot be verified MUST NOT be presented as confident.
- **FR-008**: Every quoted piece of evidence MUST appear word for word in the stored policy. Matching ignores differences in whitespace only (runs of spaces, tabs and line breaks count as one space); case and punctuation must match exactly. The quote returned in the decision MUST be the exact text from the stored policy, not the model's version.
- **FR-009**: A decision with missing or unverifiable evidence, or with unusable reasoning output, MUST be returned as UNCERTAIN with an explanation in notes.
- **FR-010**: UNCERTAIN MUST be a successful outcome, returned when the claim is ambiguous, an exclusion may or may not apply, or no reliable conclusion can be reached, and it MUST always explain why.
- **FR-011**: The selection step MUST see every exclusion in the policy, not only those most similar to the claim, and every exclusion it selects MUST receive a verdict; exclusions MUST NOT be silently skipped by code.
- **FR-012**: The system MUST return a clear not-found error for an unknown policy or claim identifier, identifying which one.
- **FR-013**: The system MUST return a clear error for invalid input and MUST NOT store invalid submissions.
- **FR-014**: If Anthropic is unavailable or rejects the API key, validation MUST return a clear `model_unavailable` error and MUST NOT return a guessed decision.
- **FR-015**: The same inputs SHOULD produce consistent decisions across repeated validations, and consistency MUST be measured by the evaluation.
- **FR-016**: Text in a policy or claim MUST be treated as data and MUST NOT influence decision rules or the result structure.
- **FR-016a**: Stored policy and claim text MUST NOT be altered by sanitization, because citations must match the original word for word. Protection is applied where the text is used (prompt construction and output verification), not by rewriting stored content. Instruction-like text found in a submission MAY be flagged in the decision notes, and MUST NOT change the decision.
- **FR-017**: The public interface MUST consist only of policy submission, claim submission and validation.
- **FR-018**: A local-only command-line tool MUST clear stored policies and claims, with options to clear everything, only policies, or only claims; it MUST require explicit confirmation (or an explicit bypass flag) and MUST report what was removed.
- **FR-019**: A local evaluation tool MUST run labelled invented cases and write local reports covering decision accuracy, UNCERTAIN precision and recall, citation validity, exclusion recall and match, invariant violations, consistency across repeated runs, and latency.
- **FR-020**: All example policies, claims, and evaluation cases in the default set MUST be invented. A real-sample set is allowed only when clearly labelled and kept outside the default set (constitution 5.0.0).
- **FR-021**: Ingestion MUST extract structured data from each document. For a policy: holder, policy number, period, and insurer, policy type, coverage type, holder, date of birth, address, policy number, period, insured risk, premium and deductible, plus clauses of kinds coverage, deductible, exclusion and condition (special conditions carry an effect: limits_coverage, waives_deductible, modifies_payment or other). For a claim: claimant, insurer document, claim number, policy number, incident type, incident and reported dates, narrative, third party, police report, alcohol or substances, items, amount and the claimant statement. The claimant statement is unverified and is never used as evidence. Every extracted value MUST appear verbatim in the stored text or be dropped; matching ignores whitespace differences only (as in FR-008), and the value that is stored is always the exact text from the document, never the model's version. Dates and money are normalized by code.
- **FR-022**: A document MUST be stored before extraction, with extraction_status pending, ready or failed. If Anthropic is unavailable or rejects the API key during ingestion, the document MUST stay pending, the service MUST return its identifier with a clear `model_unavailable` status, and extraction MUST be retried at validation or by a local command.
- **FR-023**: Validation MUST return 404 for an unknown claim or policy ID before any model call.
- **FR-024**: Validation MUST check in code that the claimant matches the policy holder (a clear mismatch is NOT_COVERED, an unclear one is UNCERTAIN) and that the incident date is inside the policy period (outside is NOT_COVERED, unknown is UNCERTAIN).
- **FR-025**: Every exclusion, condition and endorsement MUST be put in front of the clause selection step: a clause is marked `must_include` when its kind is exclusion, condition or endorsement or when a keyword scan (except, excluded, not covered, unless, provided that, subject to, does not apply) matches. The selection call sees every clause; the judgement MUST return a verdict for every selected restriction clause and every selected condition, and an incomplete answer is UNCERTAIN. Each condition gets a verdict of satisfied, not_satisfied, unverified or unknown. not_satisfied (the claim admits or shows a breach) blocks coverage and cites the condition. unverified (the claim is silent about a routine, general-duty condition) does not block coverage: the decision stands, confidence is capped slightly below the maximum and the notes ask for verification. unknown (the claim is silent about a condition that is central to the loss) gives UNCERTAIN and the notes say which fact is missing. An exclusion that already applies gives NOT_COVERED whatever the condition verdicts say. A condition marked `waives_deductible` (or given the target `deductible_waiver` by the model) never gates coverage: if satisfied the deductible is 0 and the payable amount equals the claimed amount; if not confirmed the full deductible applies and the notes say "Deductible waiver condition(s) <ids> were not shown to be met, so the full deductible applies." A multi-part condition with one part clearly not met is not_satisfied.
- **FR-026**: Conflicting endorsements or clauses with no stated precedence MUST give UNCERTAIN.
- **FR-027**: Clause selection MUST be one model call that sees every stored clause (not the policy header details such as holder, address or premium) and the extracted claim facts, items and claimant statement, and returns the ids of the clauses relevant to the claim; the full claim text is added only when extraction dropped a claim field; an unknown id is an invalid answer. The judgement MUST be one further call over only the selected clauses and the claim facts. There is no clause-review stage, agent or read-only tool. Text is never truncated, and exclusions, conditions and endorsements are never dropped. If the selected model rejects a request because its context limit is exceeded, the service MUST return UNCERTAIN with a clear note and MUST NOT retry or truncate the request. Retrieval is out of scope for this version.
- **FR-028**: (Withdrawn) Masking of personal data before model calls is out of scope for this version; see Assumptions.
- **FR-029**: When a model call fails transiently (connection error, timeout, HTTP 429 or 5xx, or an empty reply), the service MUST retry with exponential backoff: the delay doubles on each attempt up to a maximum and includes random jitter, and the number of retries is bounded. When the retries are exhausted the existing rules apply (ingestion keeps the document `pending`; validation returns 503 and never a guessed decision). A model that is not installed (HTTP 404) MUST fail immediately without retrying. Invalid model output is handled by the existing bounded schema retries and is not delayed.
- **FR-030**: Anthropic is the only model provider; there is no provider setting. It MUST support separate extraction and decision models, `ANTHROPIC_EXTRACT_MODEL` and `ANTHROPIC_DECISION_MODEL`, each falling back to `ANTHROPIC_MODEL`, which has a default. Anthropic MUST rely on the selected model’s context limit; if a request exceeds that limit, the service MUST return UNCERTAIN as specified in FR-027. The service MUST use `ANTHROPIC_API_KEY`, which MUST never be stored, logged or returned. If the key is missing or rejected, ingestion MUST store the document with extraction pending and return its identifier with a clear `model_unavailable` status; validation MUST return a clear `model_unavailable` error and no decision. The README MUST state that policy and claim text are sent to Anthropic as they are.
- **FR-031**: The repository MUST include a `.env.example` listing every environment variable the service reads, with placeholder or default values and a one-line comment each. It MUST NOT contain a real key. The real `.env` stays git-ignored, and the README MUST explain how to copy `.env.example` to `.env` and how the values are loaded.
- **FR-032**: The repository MUST include an optional web interface with three tabs: upload a policy, upload a claim, and validate. Policies and claims can be supplied by choosing a file (`.txt`, `.md`, `.docx`, `.pdf`) or by pasting text, and the interface shows the returned identifier, extraction status and extracted details. The validate tab takes a claim identifier and a policy identifier and shows the decision, applicable coverage and exclusions, deductible, confidence, evidence quotes and notes, with a clear human-review message for UNCERTAIN. The interface MUST talk to the service only through the public endpoints (FR-017), MUST NOT offer any way to clear data, shows the service's errors clearly, and runs as a separate process from the API. Its dependencies are an optional install extra and are not needed to run the service or its tests.
- **FR-033**: The extraction model MUST copy key parts of the policy into fixed sections: identification (insurer, policy type, policy number, coverage type, period), policyholder (name, date of birth, address), insured risk (description, identifier), financial terms (premium, deductible), coverage (one verbatim text block of the insuring agreement), exclusions (clause id and text), special conditions (clause id, text, effect) and extraction notes. Code MUST NOT segment the policy; it verifies every value against the unchanged text (whitespace-only differences are tolerated and the stored value is the policy's own slice). Unverifiable header values MUST be dropped and listed in `dropped_fields`. Unverifiable coverage, exclusion or condition text, or no such text at all, MUST be sent back to the model as a problem to fix and, if it still fails, MUST make extraction `failed` with an `extraction failed:` error and no clauses. There is no coverage-percentage check and no classification of non-clause material. The sections become clauses: `coverage` (the whole block), `deductible` (from the financial terms), each exclusion under its own id (for example `Article 5.1`, or E1, E2 when none) and each special condition (own id, or S1, S2). The policy text is untrusted data in the prompt and MUST NOT alter the instructions or the output schema. The store-first lifecycle (FR-022) is unchanged. A policy that is ready but was extracted in an older format (no `extraction_version`) is re-extracted.
- **FR-034**: Decision rules in code: UNCERTAIN is first-class (ambiguous wording, partially matching qualifying criteria, missing corroborating evidence). The deductible comes from the clause the model names or, if none, the policy's `deductible` clause; PARTIAL needs excluded items, a limit clause with a single amount, or a covered proportion; deductible and payable amounts are returned only for COVERED or PARTIAL. The model never states or computes money.

### Key Entities

- **Policy**: An insurance policy document with an identifier, original text, extraction status, extracted insurer, policy type, coverage type, holder, policy number, period, insured risk, premium and deductible text, an extraction note and, once extracted, clauses (coverage, deductible, exclusions, special conditions).
- **Clause**: An identified section of a policy that can be cited, with its label and exact text, and (for conditions) an effect.
- **Claim**: A claim report with an identifier, extraction status, extracted claimant, incident date and items, describing the incident, nature of damage, circumstances and, when it can be determined, a claimed amount with a record of how it was determined.
- **Coverage Decision**: The result of validating a claim against a policy: decision, applicable coverage, applicable exclusions, deductible, covered and excluded amounts (PARTIAL only), evidence, confidence and notes.
- **Citation**: A verbatim quote from a policy clause supporting a decision, with the clause it came from.
- **Evaluation Case**: An invented, labelled policy and claim pair with the expected decision, used for measuring quality.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of quotes in returned decisions appear word for word in the stored policy.
- **SC-002**: 0 decisions are returned as confident when their evidence is missing or unverifiable.
- **SC-003**: On the labelled invented evaluation set, the covered, exclusion-blocked and ambiguous scenarios are each classified as expected, with decision accuracy reported and every ambiguous case reaching UNCERTAIN.
- **SC-004**: Exclusion recall on the evaluation set is reported, and no case where a relevant exclusion exists is decided without taking it into account.
- **SC-005**: Repeated validation of the same pair yields the same decision in the evaluation's consistency measure, with any inconsistency reported.
- **SC-006**: 100% of unknown identifiers, invalid inputs and unavailable-provider situations produce a clear error (`model_unavailable` for provider or key failures) and never a guessed decision.
- **SC-007**: 0 decisions contain a deductible unless the decision is COVERED or PARTIAL, and 0 PARTIAL decisions lack a stated covered and excluded amount.
- **SC-008**: A claim containing instruction-like text produces the same decision as the same claim without it.
- **SC-009**: A developer can clear all, only policies, or only claims in one command and see what was removed.
- **SC-010**: An adjuster receives a decision for a typical policy and claim within a time that is acceptable for interactive review, with latency measured and reported by the evaluation.
- **SC-011**: Extraction accuracy and exclusion recall (including inline exceptions) are reported by the evaluation on invented cases.
- **SC-012**: (Withdrawn with FR-028.)
- **SC-013**: In tests, transient model failures are retried with the documented backoff schedule and no real waiting (the sleep is injected), 404 for a missing model is never retried, and exhausted retries end in `pending` at ingestion or 503 at validation.

## Assumptions

- Users are claims adjusters and systems supporting them, calling the service programmatically. A small optional web interface (FR-032) exists for trying the service by hand.
- Policies and claims are submitted as plain text.
- Monetary values in the policy (limits, deductibles) are stated in a form that deterministic parsing can read; otherwise the result is UNCERTAIN.
- Evidence matching is word for word and ignores whitespace differences only (see FR-008), because extracted PDF and DOCX text often wraps lines differently from how a model reproduces it.
- Authentication, multi-model routing and hosted observability are out of scope for this version. The only user interface is the optional one in FR-032.
- Decisions are advisory support for adjusters, and UNCERTAIN directs a human to review.
- The reasoning provider is Anthropic, hosted (FR-030).
- The default evaluation cases are invented. A clearly labelled real-sample set may live outside the default set (constitution 5.0.0, principles VI and VII): `evals/car/` (3 cases for the sample motor policy), run with `claim-eval --cases evals/car/cases --policies evals/car/policies`, and opt-in real-API tests in `tests/anthropic/test_real_flow.py`.
- Policies are treated as untrusted input, like claims. Controlling who may submit policies is out of scope for this version and is a production concern.
- Personal-data masking is out of scope. Documents are sent to the configured model as they are. The policy and claim text, including any personal data, are sent to Anthropic. This is documented in the README.
