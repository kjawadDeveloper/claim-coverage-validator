import ast
import importlib
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from claim_validator.models import SourceFormat
from tests.conftest import StartApp, fixture_text
from tests.documents import make_docx, make_pdf
from tests.fakes import FakeReasoner

ROOT = Path(__file__).parents[2]


def api_client_type() -> Any:
    assert (ROOT / "ui/client.py").is_file(), "UI client module is not implemented"
    module = importlib.import_module("ui.client")
    return module.ApiClient


class StubServer:
    def __init__(self, status: int = 200, body: dict[str, object] | None = None) -> None:
        self.status = status
        self.body = body or {"policy_id": "pol_test", "extraction_status": "ready"}
        self.requests: list[dict[str, object]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                outer.requests.append(
                    {
                        "path": self.path,
                        "headers": {key.lower(): value for key, value in self.headers.items()},
                        "body": self.rfile.read(length),
                    }
                )
                response = json.dumps(outer.body).encode()
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(response)

            def log_message(self, *_args: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stub_server() -> Iterator[StubServer]:
    server = StubServer()
    yield server
    server.stop()


def test_upload_file_sends_expected_content_type_and_filename(
    stub_server: StubServer,
) -> None:
    client = api_client_type()(stub_server.url)
    files = [
        ("policy.txt", b"plain", "text/plain"),
        ("policy.md", b"markdown", "text/markdown"),
        (
            "policy.docx",
            b"PK synthetic docx bytes",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        ("policy.pdf", b"%PDF-synthetic", "application/pdf"),
    ]

    for filename, content, expected_type in files:
        response = client.upload_file("policy", filename, content)
        assert response["policy_id"] == "pol_test"
        request = stub_server.requests[-1]
        assert request["path"] == "/policies"
        assert request["headers"]["content-type"] == expected_type
        assert request["headers"]["x-filename"] == filename
        assert request["body"] == content


def test_uploaded_file_types_reach_the_real_service_with_the_correct_format_and_name(
    start_app: StartApp,
) -> None:
    policy_text = fixture_text("policy_homeowner.md")
    files = [
        ("policy.txt", policy_text.encode(), SourceFormat.PLAIN),
        ("policy.md", policy_text.encode(), SourceFormat.MARKDOWN),
        ("policy.docx", make_docx(policy_text.splitlines()), SourceFormat.DOCX),
        (
            "policy.pdf",
            make_pdf(["1.1 We cover fire.", "2.1 We exclude flood."]),
            SourceFormat.PDF,
        ),
    ]
    app = start_app(FakeReasoner())
    client = api_client_type()(app.client.base_url)

    for filename, content, expected_format in files:
        response = client.upload_file("policy", filename, content)
        policy_id = response["policy_id"]
        stored = app.repository.get_policy(str(policy_id))
        assert stored is not None
        assert stored.source_format is expected_format
        assert stored.filename == filename


def test_pasted_text_uses_json_and_validation_parses_success(
    stub_server: StubServer,
) -> None:
    stub_server.body = {"claim_id": "clm_test", "extraction_status": "ready"}
    client = api_client_type()(stub_server.url)

    response = client.submit_text("claim", "invented claim text")

    assert response["claim_id"] == "clm_test"
    request = stub_server.requests[-1]
    assert request["path"] == "/claims"
    assert request["headers"]["content-type"] == "application/json"
    assert json.loads(request["body"]) == {"text": "invented claim text"}


def test_service_errors_become_short_messages(stub_server: StubServer) -> None:
    client_type = api_client_type()
    service_error_type = importlib.import_module("ui.client").ServiceError
    errors = {
        404: "not found",
        413: "too large",
        415: "not supported",
        422: "invalid",
        503: "unavailable",
    }

    for status, expected in errors.items():
        stub_server.status = status
        stub_server.body = {"error": {"code": "error", "message": "server detail"}}
        with pytest.raises(service_error_type, match=expected):
            client_type(stub_server.url).validate("clm_test", "pol_test")


def test_ui_client_does_not_import_streamlit() -> None:
    assert (ROOT / "ui/client.py").is_file(), "UI client module is not implemented"
    tree = ast.parse((ROOT / "ui/client.py").read_text())
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    assert "streamlit" not in imported
