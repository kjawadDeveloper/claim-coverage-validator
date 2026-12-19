* [ ] 

# Feature Specification: Local Document Debug Logging

**Feature Branch**: `main` (existing working branch; no new branch created)

**Created**: 2026-12-18

**Status**: Draft

**Input**: Add switchable local diagnostic logs to investigate missing policy extraction text and understand what is submitted, extracted and stored for claims.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Diagnose Policy Extraction (Priority: P1)

As a local developer, I want to inspect a policy submission, the model's proposed sectioned extraction, and the clauses finally stored so I can diagnose omissions and dropped values.

**Why this priority**: Missing or dropped policy text can affect a coverage decision, so the proposed and stored extraction must be inspectable.

**Independent Test**: Enable document diagnostics, submit a synthetic policy whose model extraction contains a value not found in the text, and compare the emitted policy text, proposed extraction and stored clauses.

**Acceptance Scenarios**:

1. **Given** document diagnostics are enabled, **When** a policy is submitted and extracted, **Then** diagnostic records identify the policy and expose the submitted text and the proposed sectioned extraction.
2. **Given** a proposed extraction value fails verification, **When** the attempt is checked, **Then** diagnostics show the rejected attempt number and proposed values with sufficient context to associate them with the policy and extraction stage.
3. **Given** extraction is verified and saved, **When** a developer inspects diagnostics, **Then** the saved policy extraction is distinguishable from the proposed extraction.

---

### User Story 2 - Trace Claim Submission (Priority: P1)

As a local developer, I want to see a submitted claim, what was extracted from it, and what was stored so I can investigate missing or incorrect claim information.

**Why this priority**: The user explicitly needs visibility across claim submission, extraction and storage.

**Independent Test**: Enable diagnostics and submit a synthetic claim with identifiable fields; compare the input, proposed extraction, verified values and stored result in the diagnostic output.

**Acceptance Scenarios**:

1. **Given** document diagnostics are enabled, **When** a claim is submitted, **Then** the diagnostic output identifies the claim and includes the submitted document text.
2. **Given** claim extraction succeeds, **When** a developer inspects diagnostic output, **Then** proposed extracted values and the verified values saved with the claim are distinguishable.
3. **Given** extraction is pending or fails, **When** a developer inspects diagnostic output, **Then** its status is visible without representing an unsaved extraction as stored.

---

### User Story 3 - Control Sensitive Diagnostics (Priority: P1)

As a local developer, I want a separate switch for document diagnostics so I can enable detailed investigation when needed and otherwise avoid exposing document contents.

**Why this priority**: Claims and policies can contain personal and financial information, so detailed output must be opt-in.

**Independent Test**: Submit synthetic documents with diagnostics disabled and enabled; verify that sensitive document diagnostics appear only when enabled while ordinary operational logs remain available.

**Acceptance Scenarios**:

1. **Given** the switch is unset or disabled, **When** a policy or claim is submitted, **Then** sensitive document diagnostics are not emitted.
2. **Given** the switch is enabled, **When** a policy or claim is submitted, **Then** detailed diagnostic records are available independently of ordinary operational logging.
3. **Given** the switch is turned off for a subsequent run, **When** another document is submitted, **Then** that run emits no sensitive document diagnostics.

### Edge Cases

- A policy extraction may have dropped header values, a rejected attempt followed by a corrected one, or fail verification (`extraction failed:`).
- Extraction may be pending, rejected, retried or fail; diagnostics must distinguish these outcomes and must not report a successful storage write before it occurs.
- Extracted fields may be absent, discarded during verification or differ from the final stored representation.
- A document or model output may itself contain sensitive information or secrets; enabling detailed diagnostics exposes its contents to local logs.
- Multiple documents and attempts may be processed close together and must remain distinguishable.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST provide a separate switch for sensitive document diagnostics, disabled by default.
- **FR-002**: When enabled, the system MUST identify each policy and claim in diagnostic output and include the submitted document text.
- **FR-003**: When enabled, the system MUST show proposed policy clauses and claim extraction values separately from verified results.
- **FR-004**: Removed. (Superseded: gap and coverage analysis belonged to the old whole-policy segmentation, which no longer exists.) Rejected attempts and the model's proposed sectioned extraction remain visible via FR-003.
- **FR-005**: When enabled, the system MUST expose the verified policy or claim data after it has been successfully stored, distinguishing it from proposed data.
- **FR-006**: Diagnostic output MUST identify pending and failed extraction outcomes and MUST NOT label an unsuccessful write as successful.
- **FR-007**: When sensitive document diagnostics are disabled, the system MUST NOT emit the submitted text, extracted document values, validation inputs and outputs or stored document contents as part of this feature's logs.
- **FR-008**: The switch MUST NOT require disabling ordinary operational logging.
- **FR-009**: The system MUST NOT deliberately include application credentials or provider configuration secrets in diagnostics; users MUST be warned that document contents can themselves contain sensitive data or secrets.
- **FR-010**: The feature MUST NOT change extraction, validation, storage, retry or public API behavior.
- **FR-011**: Documentation MUST explain enabling and disabling diagnostics, where to find output, and the risks of retained sensitive output.
- **FR-012**: Automated tests MUST use synthetic documents and verify enabled and disabled behavior, rejected policy attempts, claim extraction and storage outcomes.
- **FR-013**: When enabled, validation MUST emit events for the loaded clauses, mechanical condition verdicts, selected clause ids, the judge input and output, injection signals and the final decision, scoped to the claim ID.

### Key Entities

- **Document diagnostic**: A local event associated with a policy or claim, a lifecycle stage, and the data relevant to that stage.
- **Proposed extraction**: The model's sectioned `PolicyExtraction` or `ClaimExtraction` dump for one attempt, before code verification.
- **Diagnostic switch**: An independently configurable control governing sensitive document diagnostic output.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For a synthetic policy with a rejected extraction value, a developer can identify the rejected attempt, its proposed values and the associated policy from diagnostic output.
- **SC-002**: For a synthetic claim, a developer can trace the submitted text, proposed extracted values and successfully stored verified values using its identifier.
- **SC-003**: In all automated disabled-mode scenarios, none of the synthetic document text or extracted values appear in sensitive diagnostic output.
- **SC-004**: In all automated storage-failure scenarios, diagnostic output does not report the failed write as successful.

## Assumptions

- Detailed diagnostics are intended for controlled local debugging and are disabled unless explicitly enabled.
- A restart or subsequent run may be needed after changing the switch.
- Diagnostic logs can persist in terminal output or log files; enabling them does not redact sensitive document contents.
- The change provides observability only; it does not repair failed extraction or automatically re-extract existing documents.
