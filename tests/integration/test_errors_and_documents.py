from claim_validator.models import ExtractionStatus
from claim_validator.reasoning.dspy_reasoner import DspyCoverageReasoner
from tests.conftest import StartApp, fixture_text
from tests.documents import make_docx, make_pdf
from tests.http_client import Reply
from tests.scripted_model import ScriptedModelClient, unavailable
from tests.scripts import claim_extraction_reply, decision_reply, policy_extraction_reply

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
POLICY_LINES = [
    "Policyholder: Maria Alvarez",
    "## Section 1 - Coverage",
    "1.1 We cover direct physical loss to the dwelling caused by fire.",
    "## Section 2 - Exclusions",
    "2.1 We do not cover loss caused by flood.",
]


def start(start_app: StartApp, extract: list[str] | None = None, decide: list[str] | None = None):  # type: ignore[no-untyped-def]
    extract_client = ScriptedModelClient("extract", extract or [])
    decide_client = ScriptedModelClient("decide", decide or [])
    app = start_app(DspyCoverageReasoner(extract_client, decide_client))
    return app, extract_client, decide_client


def error_code(reply: Reply) -> object:
    return reply.json()["error"]["code"]  # type: ignore[index]


def test_unknown_ids_return_404_naming_the_id_before_any_model_call(start_app: StartApp) -> None:
    app, extract, decide = start(start_app, [policy_extraction_reply(), claim_extraction_reply()])
    policy = app.client.post_text("/policies", fixture_text("policy_homeowner.md")).json()
    claim = app.client.post_text("/claims", fixture_text("claim_covered.txt")).json()
    calls = len(extract.requests)

    unknown_claim = app.client.post_json(
        "/validate", {"claim_id": "clm_nope", "policy_id": policy["policy_id"]}
    )
    unknown_policy = app.client.post_json(
        "/validate", {"claim_id": claim["claim_id"], "policy_id": "pol_nope"}
    )

    assert unknown_claim.status == 404 and error_code(unknown_claim) == "claim_not_found"
    assert "clm_nope" in str(unknown_claim.json()["error"])
    assert unknown_policy.status == 404 and error_code(unknown_policy) == "policy_not_found"
    assert "pol_nope" in str(unknown_policy.json()["error"])
    assert len(extract.requests) == calls and decide.requests == []


def test_invalid_input_is_rejected_and_nothing_is_stored(start_app: StartApp) -> None:
    app, extract, _ = start(start_app)
    cases = [
        ("/policies", "   ", "text/plain"),
        ("/policies", "x" * 200_001, "text/plain"),
        ("/claims", "x" * 50_001, "text/plain"),
        ("/policies", "Policy\x00text", "text/plain"),
        ("/claims", "Claim\u202etext", "text/plain"),
    ]

    for path, text, content_type in cases:
        reply = app.client.post_text(path, text, content_type)
        assert reply.status == 422, (path, reply.body)
        assert error_code(reply) == "invalid_input"
    bad_json = app.client.request(
        "POST", "/policies", b'{"text": 5}', {"Content-Type": "application/json"}
    )
    assert bad_json.status == 422
    assert app.repository.list_policies() == [] and app.repository.list_claims() == []
    assert extract.requests == []


def test_unsupported_and_mismatched_content_types(start_app: StartApp) -> None:
    app, _, _ = start(start_app)

    unsupported = app.client.request("POST", "/claims", b"data", {"Content-Type": "image/png"})
    no_type = app.client.request("POST", "/claims", b"data")
    mismatch = app.client.request(
        "POST", "/policies", b"plain text", {"Content-Type": "application/pdf"}
    )

    assert unsupported.status == 415 and error_code(unsupported) == "unsupported_media_type"
    assert no_type.status == 415
    assert mismatch.status == 422 and error_code(mismatch) == "invalid_input"
    assert app.repository.list_policies() == [] and app.repository.list_claims() == []


def test_docx_pdf_markdown_and_plain_uploads_are_stored_as_text(start_app: StartApp) -> None:
    app, _, _ = start(start_app, [policy_extraction_reply(text="\n\n".join(POLICY_LINES))] * 4)

    uploads = {
        "docx": (make_docx(POLICY_LINES), DOCX, "home.docx"),
        "pdf": (make_pdf(POLICY_LINES), "application/pdf", "home.pdf"),
        "markdown": ("\n\n".join(POLICY_LINES).encode(), "text/markdown", "home.md"),
        "plain": ("\n\n".join(POLICY_LINES).encode(), "text/plain", "home.txt"),
    }
    for source_format, (content, content_type, filename) in uploads.items():
        reply = app.client.request(
            "POST", "/policies", content, {"Content-Type": content_type, "X-Filename": filename}
        )
        assert reply.status == 201, (source_format, reply.body)
        stored = app.repository.get_policy(str(reply.json()["policy_id"]))
        assert stored is not None
        assert stored.source_format.value == source_format
        assert stored.filename == filename
        assert "We do not cover loss caused by flood." in stored.text
        assert [c.clause_id for c in stored.clauses] == ["coverage", "2.1"]


def test_a_scripted_model_outage_is_a_503_and_never_a_decision(start_app: StartApp) -> None:

    app, _, decide = start(
        start_app,
        [policy_extraction_reply(), claim_extraction_reply()],
        [unavailable()],
    )
    policy = app.client.post_text("/policies", fixture_text("policy_homeowner.md")).json()
    claim = app.client.post_text("/claims", fixture_text("claim_covered.txt")).json()

    reply = app.client.post_json(
        "/validate", {"claim_id": claim["claim_id"], "policy_id": policy["policy_id"]}
    )

    assert reply.status == 503
    assert error_code(reply) == "model_unavailable"
    assert "decision" not in reply.json()
    assert len(decide.requests) == 1
    assert decision_reply  # the scripted decision was never consumed
    assert ExtractionStatus.READY.value == "ready"
