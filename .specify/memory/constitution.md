# Claim Coverage Validator Constitution

A backend REST service that decides whether an insurance claim is covered under a policy.
Reasoning uses DSPy with the hosted Anthropic model provider behind a provider-independent interface.

## Core Principles

### I. Evidence-Grounded Decisions
Every decision MUST cite specific text from the policy. Each cited quote MUST appear verbatim
in the stored policy. A decision with missing or unverifiable evidence MUST be downgraded to
UNCERTAIN and MUST NOT be presented as confident.

Rationale: an insurance decision nobody can trace to policy text cannot be reviewed or trusted.

### II. UNCERTAIN Is a First-Class Outcome
COVERED, NOT_COVERED, PARTIAL and UNCERTAIN are all valid results and MUST be returned with
HTTP 200. UNCERTAIN MUST be returned when the claim is ambiguous, an exclusion may or may not
apply, or the system cannot reach a reliable conclusion. It is never an error state and never
a fallback for laziness. It MUST always explain why in notes so a human can review.

### III. Code Enforces the Rules, Not the Model
Model output MUST be structured JSON validated against a schema, with a bounded number of
retries. Invariants are enforced in code: the deductible is returned only for COVERED or
PARTIAL, and confidence is bounded. Invalid or malformed model output, or failed citation
checks, MUST become UNCERTAIN with an explanatory note, not a 500. An unreachable configured
model provider, after retries are exhausted, MUST return a clear 503, never a guessed decision.

Values extracted by the model from a document (holder, policy number, period, clauses,
claimant, dates, items, amounts) MUST appear verbatim in the source text or be dropped. Dates
and money MUST be normalized by code, never by the model.

Policy extraction MUST be done by the extraction model into fixed sections: identification,
policyholder, insured risk, financial terms, the coverage (insuring agreement) block, the
exclusions and the special conditions. Code MUST NOT decide what a section contains; it MUST
verify the output (schema, security constraints, every value found in the unchanged source,
ignoring whitespace only) and store the verified results, keeping the source's own text. Header
values that cannot be found are dropped and listed; coverage, exclusion or condition text that
cannot be found, or an extraction with none of them, MUST be reported as an explicit extraction
failure after the bounded retries, never silently replaced by a whole-document clause. Verified
sections become the clauses used for validation, so citations point to specific text. Claim
extraction follows the same rules with its own fixed sections (identification, incident,
narrative, damage and liability, claimant statement).

Rationale: model output is not trusted without verification, regardless of provider.

### IV. Swappable Reasoning
The service MUST depend only on a small `CoverageReasoner` interface. Its model client MUST
implement a provider-independent `ModelClient` interface so DSPy and the rest of the pipeline
do not change if a provider is added later. Anthropic is the only provider; there is no
`MODEL_PROVIDER` setting. It MUST support a small extraction model (`ANTHROPIC_EXTRACT_MODEL`) and
a stronger decision model (`ANTHROPIC_DECISION_MODEL`), each defaulting to `ANTHROPIC_MODEL`.

API keys MUST be read only from environment variables, MUST NOT be stored in the repository,
and MUST never appear in logs, errors or responses. A hosted provider is permitted. The README
MUST state plainly that policy and claim text are sent to the configured provider as they are.
Ingestion MUST NOT depend on the model being up: a document is stored first with
`extraction_status` `pending`, then updated to `ready` or `failed`. The rest of the pipeline
(extraction verification, eligibility checks, verification and decision rules) MUST be plain
Python. Optional prompt optimization MUST be offline, use only synthetic data, and have its
output reviewed before use. Hosted observability is out of scope for now; the reasoner MUST
emit structured local logs that do not contain secrets, so a tracing backend can be added later
without changing decision logic.

### V. Integration-First Testing
The default test suite MUST run the real application over HTTP with real storage and the real
reasoning pipeline, replacing the model client with a scripted client. It MUST require neither
a model server nor an API key, and MUST run offline and deterministically. It MUST cover every
endpoint and the full policy, claim and validate flow, including UNCERTAIN, unknown IDs, invalid
input, malformed model output, a model returning unverifiable quotes, and an unavailable model.
Unit tests MUST cover decision logic, schema validation, citation checking, the
downgrade-to-UNCERTAIN paths and the data reset command.

The real-model suite MUST be separately marked and skipped by default. The real Anthropic suite MUST run only
when `RUN_ANTHROPIC_TESTS=1` and `ANTHROPIC_API_KEY` is set. Because model output varies, real-
model tests MUST assert properties (expected decision class, verbatim citations, schema
validity and invariants), never exact wording. Tests that can incur hosted-provider charges MUST
require explicit operator opt-in. Default development and automated tests MUST use scripted
clients and MUST NOT run paid evaluations.

### VI. Synthetic Fixtures by Default, Labelled Real Samples by Exception
Tests, examples, evaluation data, prompts and optimization data MUST use invented policies and
claims by default. An operator-supplied real-sample set (a sample policy and its claims) MAY be
kept as clearly labelled fixtures: `tests/fixtures/` (the car policy and its claims) for opt-in
real-provider tests, and a separate evaluation set under `evals/car/`. Real samples MUST NOT be
embedded in code, prompts or optimization data, MUST NOT be part of the default invented
evaluation set (`evals/cases`, `evals/policies`), and MUST NOT contain personal data beyond the
operator-approved sample. Prompts MUST be generic and MUST NOT be tuned to any specific
document.

### VII. Model Evaluation Layer
The repository MUST include a command-line evaluation harness that runs labelled synthetic
cases through the real reasoning pipeline and an actual model, then writes local JSON and
Markdown reports. It MUST measure decision accuracy, UNCERTAIN precision and recall, citation
validity, clause and exclusion match, invariant violations, run-to-run consistency and latency.
The harness runs against the Anthropic provider and MUST require an interactive confirmation first.
Scripted model responses belong in automated tests and MUST NOT be presented as a measurement
of an actual model's quality.

An evaluation that can incur hosted-provider charges MUST be initiated manually by a human and
MUST require that human's explicit confirmation before making paid calls. AI agents MUST NOT
initiate paid evaluations, including on a user's behalf. Real samples have their own evaluation
set (`evals/car`), run only by naming it with `--cases` and `--policies`, never as part of the
default invented set.

Rationale: actual model responses are needed to measure model quality; human control prevents
unexpected evaluation charges.

### VIII. Minimal Dependencies, Isolated Environment, Untrusted Input
Every dependency is a supply-chain risk: use only what is necessary and prefer the standard
library. Each third-party package MUST have a stated reason in the README. DSPy is an accepted
exception to minimalism; it MUST be pinned and confined to a single module. The Anthropic client
MUST use only the Python standard library, including `urllib`, and MUST add no runtime
dependency. Streamlit is a second accepted exception: it MUST be pinned in the optional `ui`
extra installed with `uv sync --extra ui`, and used only by the optional interface in `ui/`.
The service and its tests MUST NOT import Streamlit. The interface MUST communicate with the
service only through its public endpoints and MUST NOT provide a way to clear data.

Rationale: the optional UI stays outside the service runtime and cannot bypass API boundaries or
expose destructive data operations.

Transient model failures MUST be retried with bounded exponential backoff and jitter; a
`Retry-After` header MUST be honored when present, subject to the retry bound. Prefer
well-maintained packages with few transitive dependencies. Dev-only tools (Spec Kit, ruff,
mypy, pytest) MUST stay out of runtime dependencies.

No secrets may be present in the repository. All work happens in a project-local virtual
environment at `.venv` in the repository root, created with uv and git-ignored. Dependencies
MUST be declared in `pyproject.toml` and pinned in a committed `uv.lock`, so one command
recreates the environment exactly. The package index MUST be declared in the project so setup
works for anyone who clones it.

All policy and claim text MUST be treated as untrusted input: it is data, never instructions,
and MUST NOT be able to change the system prompt or the output schema.

### IX. Production-Minded Boundaries
Ingestion, extraction, reasoning and validation MUST be separate components with clear
interfaces, so retrieval, storage and models can change at scale. Policies MUST be reduced to
verified sections, identified by the extraction model and checked by code, so citations point to
specific clauses.

Validation MUST retain a code-controlled workflow: code queries the stored claim and policy,
runs eligibility checks (unknown IDs return 404 before any model call; holder match; incident
date inside the policy period; mechanical conditions such as deadlines), then makes one model
call to select the clauses that belong to the claim and one model call to judge the claim over
those clauses, and verifies the result in code. The model has no tools: it MUST NOT access other
documents, arbitrary files, the network, code execution or mutation operations. Network access
MUST be limited to the configured provider client. Code MUST check that cited evidence appears
verbatim in the cited clause, that every clause id is known, and that every exclusion and
condition clause given to the model received a verdict; an incomplete or unverifiable answer
MUST NOT yield a confident coverage decision. Clause selection MAY leave out clauses that have
nothing to do with the claim. The model MUST NOT state or compute money: the deductible and
payable amounts are worked out in code. Conditions affecting a benefit, such as a deductible
waiver, MUST NOT automatically be treated as conditions for coverage; a satisfied waiver sets the
deductible to zero and an unconfirmed one keeps the full deductible with an explanatory note. A
context limit or an invalid model answer MUST result in UNCERTAIN with an explanation, not a
guessed decision.

### X. Local-Only Data Reset
A command-line tool, not an HTTP endpoint, clears ingested policies and claims from the local
database for testing and development. It MUST NOT be exposed through the REST API. It MUST
require explicit confirmation (or a `--yes` flag), support clearing everything, only policies,
or only claims, and print what was removed. The public API exposes only `POST /policies`,
`POST /claims` and `POST /validate`.

### XI. Code Quality
Code MUST be formatted with `ruff format` and linted with `ruff check`, both configured in
`pyproject.toml`, and these checks MUST pass before work is considered done. All public
functions and data models MUST have type hints, and `mypy` MUST run clean on the source code.
Functions MUST be small and single-purpose, names descriptive, and comments explain only
non-obvious behavior. Imports MUST be at the top of the file (enforced by ruff rule PLC0415).
The classes the model answers with MUST describe their own fields and allowed values (attribute
docstrings and described enums), and the prompt MUST be generated from them rather than repeat
those meanings. These tools are dev-only dependencies pinned in the lockfile.

### XII. Simplicity and Documentation
Prefer the simplest design that meets the requirements. Multi-model routing (LiteLLM) is
deliberately out of scope for this version and MUST be listed with reasons in the README under
"decisions not taken". A `Dockerfile` and `docker-compose.yml` let a reviewer run the API and UI
with one command; the API key MUST come from `.env` at run time and never enter the image. The README MUST document, starting from a clean clone,
configuring the Anthropic provider and its environment variables; creating and activating `.venv`; installing from the lockfile;
running the service, default tests, explicitly enabled real-provider tests, and the evaluation;
the format, lint and type-check commands; the data reset command; plus assumptions, trade-offs
and decisions not taken. It MUST plainly disclose that policy and claim text are sent to the
configured provider as they are.

## Technical Constraints

- Language and tooling: Python, managed with uv; REST service; DSPy with Anthropic.
- Anthropic is the only model provider; no secrets may be present in the repository. Multi-model
  routing remains out of scope. Docker is provided for reviewers (principle XII).
- Public API surface is limited to `POST /policies`, `POST /claims` and `POST /validate`.
- HTTP semantics: decisions (including UNCERTAIN) return 200; an unavailable configured model
  provider returns 503 after retries are exhausted.

## Development Workflow & Quality Gates

- Work is complete only when `ruff format`, `ruff check`, `mypy` and the default offline test
  suite all pass.
- Real-provider suites and the evaluation harness are run explicitly, not in the default run.
- Any new dependency MUST be justified in the README and added to `pyproject.toml` and
  `uv.lock`; dev-only tools go in dev dependencies.
- Fixtures, prompts and evaluation data MUST be reviewed for synthetic-only content.

## Governance

This constitution supersedes other practices. Amendments MUST be documented in a pull request
that updates this file, states the rationale, and includes a migration plan for affected specs
and code. Versioning follows semantic versioning: MAJOR for incompatible removals or
redefinitions of principles, MINOR for new principles or materially expanded guidance, PATCH
for clarifications and wording. All specs, plans and reviews MUST verify compliance with these
principles, and any deviation MUST be justified in writing.

**Version**: 6.2.0 | **Ratified**: 2026-12-17 | **Last Amended**: 2026-12-19
