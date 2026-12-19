"""The only module that imports dspy. Everything else talks to CoverageReasoner."""

import logging
import time
from collections.abc import Callable
from typing import Any

import dspy
from dspy.adapters.chat_adapter import FieldInfoWithName
from dspy.adapters.utils import translate_field_type
from dspy.lm15 import Message, Request, Response, TextPart, Usage
from dspy.utils.exceptions import AdapterParseError
from pydantic import BaseModel

from claim_validator.logging_setup import document_debug_enabled, document_debug_event, log_event
from claim_validator.models import Claim, Policy
from claim_validator.reasoning.base import (
    ChatMessage,
    ExtractionVerificationError,
    InvalidModelOutputError,
    ModelClient,
    ModelUnavailableError,
)
from claim_validator.reasoning.prompts import (
    DECIDE_INSTRUCTIONS,
    EXTRACT_CLAIM_INSTRUCTIONS,
    EXTRACT_POLICY_INSTRUCTIONS,
    SELECT_INSTRUCTIONS,
    render_claim_inputs,
    render_decision_inputs,
    render_policy_inputs,
    render_selection_inputs,
)
from claim_validator.reasoning.schema_text import describe_schema
from claim_validator.schemas import (
    ClaimExtraction,
    ClauseSelection,
    Decision,
    PolicyExtraction,
    ReasonerInput,
    ReasonerOutput,
)
from claim_validator.verification.policy_sections import check_policy_sections
from claim_validator.verification.quotes import locate_verbatim


class _DecideSignature(dspy.Signature):  # type: ignore[misc]
    feedback: str = dspy.InputField(desc="Why the previous answer was rejected; empty at first")
    delimiter: str = dspy.InputField(desc="Token that fences the data blocks")
    claimant_statement: str = dspy.InputField(
        desc="The claimant's own unverified argument, as a data block"
    )
    claim_facts: str = dspy.InputField(
        desc="Extracted claim facts (incident, third party, police, alcohol), as a data block"
    )
    claim_items: str = dspy.InputField(desc="Claimed items by index, as a data block")
    policy: str = dspy.InputField(desc="The policy clauses as [id] (kind) text, as a data block")
    restriction_ids: str = dspy.InputField(desc="Clause ids that need a restriction verdict")
    condition_ids: str = dspy.InputField(desc="Clause ids that need a condition verdict")
    code_condition_verdicts: str = dspy.InputField(desc="Condition verdicts already decided")
    result: ReasonerOutput = dspy.OutputField()


class _SelectSignature(dspy.Signature):  # type: ignore[misc]
    feedback: str = dspy.InputField(desc="Why the previous answer was rejected; empty at first")
    delimiter: str = dspy.InputField(desc="Token that fences the data blocks")
    policy_clauses: str = dspy.InputField(desc="The policy clauses as [id] (kind) text")
    claim_facts: str = dspy.InputField(desc="Extracted claim facts, as a data block")
    claim_items: str = dspy.InputField(desc="Claimed items by index, as a data block")
    claimant_statement: str = dspy.InputField(desc="The claimant's unverified argument")
    claim_text: str = dspy.InputField(desc="The full claim, only when facts were not extracted")
    clause_ids: str = dspy.InputField(desc="Every clause id of the policy, as a data block")
    result: ClauseSelection = dspy.OutputField()


class _ExtractPolicySignature(dspy.Signature):  # type: ignore[misc]
    feedback: str = dspy.InputField(desc="Why the previous answer was rejected; empty at first")
    delimiter: str = dspy.InputField(desc="Token that fences the data blocks")
    policy: str = dspy.InputField(desc="The policy text, as a data block")
    result: PolicyExtraction = dspy.OutputField()


class _ExtractClaimSignature(dspy.Signature):  # type: ignore[misc]
    feedback: str = dspy.InputField(desc="Why the previous answer was rejected; empty at first")
    delimiter: str = dspy.InputField(desc="Token that fences the data blocks")
    claim: str = dspy.InputField(desc="The claim text, as a data block")
    result: ClaimExtraction = dspy.OutputField()


_DECIDE = _DecideSignature.with_instructions(DECIDE_INSTRUCTIONS)
_SELECT = _SelectSignature.with_instructions(SELECT_INSTRUCTIONS)
_EXTRACT_POLICY = _ExtractPolicySignature.with_instructions(EXTRACT_POLICY_INSTRUCTIONS)
_EXTRACT_CLAIM = _ExtractClaimSignature.with_instructions(EXTRACT_CLAIM_INSTRUCTIONS)

_LOGGER = logging.getLogger("claim_validator.reasoner")


class _ClassAdapter(dspy.JSONAdapter):  # type: ignore[misc]
    """Shows the model each answer class as compact text instead of a JSON schema."""

    def format_field_structure(self, signature: Any) -> str:
        def structure(fields: dict[str, Any], role: str) -> str:
            return str(
                self.format_field_with_value(
                    fields_with_values={
                        FieldInfoWithName(name=name, info=info): _field_note(name, info)
                        for name, info in fields.items()
                    },
                    role=role,
                )
            )

        classes = [
            describe_schema(info.annotation, name)
            for name, info in signature.output_fields.items()
            if _is_model(info.annotation)
        ]
        return "\n\n".join(
            [
                "All interactions will be structured in the following way, with the appropriate "
                "values filled in.",
                "Inputs will have the following structure:",
                structure(signature.input_fields, "user"),
                "Outputs will be a JSON object with the following fields.",
                structure(signature.output_fields, "assistant"),
                *classes,
            ]
        )


def _is_model(annotation: Any) -> bool:
    return isinstance(annotation, type) and issubclass(annotation, BaseModel)


def _field_note(name: str, info: Any) -> str:
    if _is_model(info.annotation):
        return f"{{{name}}}        # note: the value you produce follows the structure below"
    return str(translate_field_type(name, info))


def _text(parts: Any) -> str:
    """Render message parts as plain text, since model clients exchange text only."""
    rendered: list[str] = []
    for part in parts:
        if isinstance(part, TextPart):
            rendered.append(part.text)
    return "".join(rendered) if len(rendered) < 2 else "\n".join(rendered)


def _chat_messages(request: Request) -> list[ChatMessage]:
    """Plain system/user/assistant messages: tool results become user turns, empties are
    skipped, and neighbours with the same role are merged."""
    messages: list[ChatMessage] = []
    if request.system is not None:
        system = request.system if isinstance(request.system, str) else _text(request.system)
        messages.append({"role": "system", "content": system})
    for message in request.messages:
        content = _text(message.parts)
        role = "user" if message.role in ("tool", "developer") else message.role
        if not content.strip():
            continue
        if messages and messages[-1]["role"] == role and role != "system":
            messages[-1] = {"role": role, "content": messages[-1]["content"] + "\n\n" + content}
        else:
            messages.append({"role": role, "content": content})
    return messages


class _ClientEngine:
    """Lets DSPy talk to a ModelClient; remembers the client's own error for the caller."""

    def __init__(self, client: ModelClient) -> None:
        self._client = client
        self.last_error: Exception | None = None

    def complete(self, request: Request) -> Response:
        messages = _chat_messages(request)
        try:
            content = self._client.complete(messages)
        except Exception as error:
            self.last_error = error
            raise
        return Response(
            id=None,
            model="claim-validator",
            message=Message.assistant([TextPart(content)]),
            finish_reason="stop",
            usage=Usage(input_tokens=0, output_tokens=0, total_tokens=0),
        )


def _decision_problems(output: ReasonerOutput, request: ReasonerInput) -> list[str]:
    """Problems the model can fix by answering again; the final checks still run in code."""
    given_restrictions = {entry.clause_id for entry in output.restriction_verdicts}
    given_conditions = {entry.clause_id for entry in output.condition_verdicts}
    missing_restrictions = [c for c in request.restriction_ids if c not in given_restrictions]
    missing_conditions = [
        c
        for c in request.condition_ids
        if c not in given_conditions and c not in request.code_condition_verdicts
    ]
    problems: list[str] = []
    if missing_restrictions or missing_conditions:
        problems.append(
            "missing verdicts for restriction clause(s) "
            f"{missing_restrictions or 'none'} and condition clause(s) "
            f"{missing_conditions or 'none'}"
        )
    if output.decision is not Decision.UNCERTAIN:
        problems += _evidence_problems(output, request)
    return problems


def _evidence_problems(output: ReasonerOutput, request: ReasonerInput) -> list[str]:
    if not output.evidence:
        return [
            "evidence is empty; a decision other than UNCERTAIN needs at least one evidence "
            "quote copied word for word from a clause"
        ]
    texts = {clause.clause_id: clause.text for clause in request.clauses}
    return [
        f"the quote for clause {item.clause_id} is not found word for word in that clause"
        for item in output.evidence
        if item.clause_id not in texts or locate_verbatim(texts[item.clause_id], item.quote) is None
    ]


def _require_verifiable_sections(output: PolicyExtraction, text: str) -> None:
    """Send section problems back to the model; final verification still runs in code."""
    problems = check_policy_sections(text, output).problems
    if problems:
        raise ExtractionVerificationError("extraction failed: " + "; ".join(problems))


def _require_a_complete_decision(output: ReasonerOutput, request: ReasonerInput) -> None:
    problems = _decision_problems(output, request)
    if problems:
        raise InvalidModelOutputError("; ".join(problems))


class DspyCoverageReasoner:
    """Runs extraction and the coverage decision as DSPy programs over two model clients."""

    def __init__(
        self,
        extract_client: ModelClient,
        decision_client: ModelClient,
        max_retries: int = 0,
    ) -> None:
        self._extract_client = extract_client
        self._decision_client = decision_client
        self._max_retries = max_retries

    def extract_policy(self, text: str) -> PolicyExtraction:
        inputs = render_policy_inputs(text)
        result = self._predict(
            _EXTRACT_POLICY,
            self._extract_client,
            "extract_policy",
            inputs,
            check=lambda output: _require_verifiable_sections(output, text),
            document_text=text,
        )
        assert isinstance(result, PolicyExtraction)
        return result

    def extract_claim(self, text: str) -> ClaimExtraction:
        inputs = render_claim_inputs(text)
        result = self._predict(_EXTRACT_CLAIM, self._extract_client, "extract_claim", inputs)
        assert isinstance(result, ClaimExtraction)
        return result

    def select_clauses(self, policy: Policy, claim: Claim) -> list[str]:
        """Ask once, with the stored clauses and claim facts, which clauses fit the claim."""
        known = [clause.clause_id for clause in policy.clauses]

        def check(output: Any) -> None:
            unknown = [c for c in output.clause_ids if c not in known]
            if unknown:
                raise InvalidModelOutputError(
                    "unknown clause id(s) " + ", ".join(repr(c[:64]) for c in unknown)
                )

        result = self._predict(
            _SELECT, self._decision_client, "select", render_selection_inputs(policy, claim), check
        )
        assert isinstance(result, ClauseSelection)
        chosen = set(result.clause_ids)
        return [clause_id for clause_id in known if clause_id in chosen]

    def judge(self, request: ReasonerInput) -> ReasonerOutput:
        """Decide from the claim and only the selected clauses."""
        result = self._predict(
            _DECIDE,
            self._decision_client,
            "decide",
            render_decision_inputs(request),
            check=lambda output: _require_a_complete_decision(output, request),
        )
        assert isinstance(result, ReasonerOutput)
        return result

    def backoff_retry_counts(self) -> dict[str, int]:
        """Return retry totals for model roles when their clients expose them."""
        return {
            "extract": int(getattr(self._extract_client, "backoff_retries", 0)),
            "decision": int(getattr(self._decision_client, "backoff_retries", 0)),
        }

    def _predict(
        self,
        signature: Any,
        client: ModelClient,
        role: str,
        inputs: dict[str, str],
        check: Callable[[Any], None] | None = None,
        document_text: str | None = None,
    ) -> object:
        """Ask up to max_retries + 1 times, telling the model why its last answer was refused."""
        attempts = self._max_retries + 1
        feedback = ""
        failure: InvalidModelOutputError | None = None
        for attempt in range(1, attempts + 1):
            try:
                result = self._attempt(
                    signature, client, role, {**inputs, "feedback": feedback}, attempt
                )
                if document_debug_enabled() and isinstance(
                    result, (PolicyExtraction, ClaimExtraction)
                ):
                    try:
                        fields: dict[str, object] = {
                            "attempt": attempt,
                            "data": result.model_dump(mode="json"),
                        }
                        document_debug_event("extraction_proposed", **fields)
                    except Exception:
                        pass
                if check is not None:
                    check(result)
                return result
            except InvalidModelOutputError as error:
                failure = error
                feedback = (
                    f"Your previous answer was rejected: {str(error)[:400]} "
                    "Answer again with a single JSON object that follows the schema exactly."
                )
        raise InvalidModelOutputError(
            f"{role}: no valid answer after {attempts} attempt(s): {failure}"
        ) from failure

    def _attempt(
        self,
        signature: Any,
        client: ModelClient,
        role: str,
        inputs: dict[str, str],
        attempt: int,
    ) -> object:
        engine = _ClientEngine(client)
        lm = dspy.BaseLM(
            model=f"claim-validator/{role}",
            engine=engine,
            cache=False,
            num_retries=0,
            temperature=0,
        )
        started = time.perf_counter()
        outcome = "error"
        try:
            with dspy.context(lm=lm, adapter=_ClassAdapter()):
                result = dspy.Predict(signature)(**inputs).result
            outcome = "ok"
            return result
        except AdapterParseError as error:
            outcome = "invalid_output"
            raise InvalidModelOutputError(f"{role}: {error}") from error
        except Exception:
            if engine.last_error is not None:
                if isinstance(engine.last_error, ModelUnavailableError):
                    outcome = "unavailable"
                raise engine.last_error from None
            raise
        finally:
            log_event(
                _LOGGER,
                "model_call",
                role=role,
                attempt=attempt,
                outcome=outcome,
                latency_ms=round((time.perf_counter() - started) * 1000, 1),
            )
