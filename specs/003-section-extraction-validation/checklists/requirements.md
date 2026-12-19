# Specification Quality Checklist: Sectioned Extraction and Select-then-Judge Validation

**Purpose**: Validate specification completeness and quality
**Created**: 2026-12-18 (rewritten 2026-12-19)
**Feature**: [spec.md](../spec.md)

## Content Quality

- [ ] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [ ] No implementation details leak into specification

## Notes

- The two unchecked implementation-detail items are intentional exceptions to the generic
  checklist: the feature is defined by its extraction sections, the two-call validation, the
  existing `POST /validate` contract, scripted models and the `claim-eval` gate. These constraints
  cannot be removed without changing the request.
- The spec was rewritten after the clause-review agent was removed. FR-001, FR-008, FR-009 and
  SC-007 are marked "Removed" so cross references stay valid.
- Constitution v5.0.0 (now v6.2.0) allows a clearly labelled real-sample set outside the invented default set
  (principles VI and VII); the sample motor set (`evals/car/`, `tests/fixtures/policy_car.txt`) is that set.
- Existing `specs/001-claim-coverage-validator/spec.md` describes the earlier validation flow;
  where it conflicts with this feature, this feature and the code are the truth.
