from collections.abc import Sequence

from claim_validator.models import Clause
from claim_validator.schemas import ClaimExtraction, PolicyExtraction, ReasonerInput, ReasonerOutput
from tests.conftest import StartApp


class UnusedReasoner:
    def extract_policy(self, text: str, clauses: Sequence[Clause]) -> PolicyExtraction:
        raise AssertionError("not expected")

    def extract_claim(self, text: str) -> ClaimExtraction:
        raise AssertionError("not expected")

    def decide(self, request: ReasonerInput) -> ReasonerOutput:
        raise AssertionError("not expected")


def test_oversized_request_bodies_are_rejected_with_the_error_envelope(
    start_app: StartApp,
) -> None:
    app = start_app(UnusedReasoner(), max_body_bytes=1000)
    body = b"x" * 2000

    reply = app.client.request("POST", "/anything", body, {"Content-Type": "text/plain"})

    assert reply.status == 413
    assert reply.json()["error"]["code"] == "payload_too_large"  # type: ignore[index]


def test_the_app_serves_an_openapi_document(start_app: StartApp) -> None:
    app = start_app(UnusedReasoner())

    reply = app.client.request("GET", "/openapi.json")

    assert reply.status == 200
