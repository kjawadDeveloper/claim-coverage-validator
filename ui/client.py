import json
import urllib.error
import urllib.request
from collections.abc import Mapping

_CONTENT_TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pdf": "application/pdf",
}
_ENDPOINTS = {"policy": "/policies", "claim": "/claims"}
_ERROR_MESSAGES = {
    404: "The requested policy or claim was not found.",
    413: "The uploaded document is too large.",
    415: "This file type is not supported.",
    422: "The submitted content is invalid. Check the text or file and try again.",
    503: "The model provider is unavailable. Try again later.",
}


class ServiceError(Exception):
    """A short, user-facing explanation of an API or connection error."""

    def __init__(self, status: int | None, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class ApiClient:
    """Small standard-library client for the service's three public endpoints."""

    def __init__(self, base_url: str = "http://localhost:8000", timeout: float = 30.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    def upload_file(self, entity: str, filename: str, content: bytes) -> dict[str, object]:
        path = _ENDPOINTS.get(entity)
        if path is None:
            raise ValueError("entity must be 'policy' or 'claim'")
        extension = filename[filename.rfind(".") :].lower()
        content_type = _CONTENT_TYPES.get(extension)
        if content_type is None:
            raise ServiceError(
                None, "unsupported_media_type", "Choose a .txt, .md, .docx or .pdf file."
            )
        return self._request(
            path,
            content,
            {"Content-Type": content_type, "X-Filename": filename},
        )

    def submit_text(self, entity: str, text: str) -> dict[str, object]:
        path = _ENDPOINTS.get(entity)
        if path is None:
            raise ValueError("entity must be 'policy' or 'claim'")
        return self._request(
            path,
            json.dumps({"text": text}).encode(),
            {"Content-Type": "application/json"},
        )

    def validate(self, claim_id: str, policy_id: str) -> dict[str, object]:
        return self._request(
            "/validate",
            json.dumps({"claim_id": claim_id, "policy_id": policy_id}).encode(),
            {"Content-Type": "application/json"},
        )

    def _request(self, path: str, body: bytes, headers: Mapping[str, str]) -> dict[str, object]:
        request = urllib.request.Request(
            f"{self._base_url}{path}", data=body, headers=dict(headers), method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                payload = response.read()
        except urllib.error.HTTPError as error:
            raise self._service_error(error.code, error.read()) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            raise ServiceError(
                None, "service_unavailable", "Could not connect to the service."
            ) from None
        try:
            result = json.loads(payload)
        except (ValueError, UnicodeDecodeError):
            raise ServiceError(
                None, "invalid_response", "The service returned an unreadable response."
            ) from None
        if not isinstance(result, dict):
            raise ServiceError(
                None, "invalid_response", "The service returned an unreadable response."
            )
        return result

    def _service_error(self, status: int, body: bytes) -> ServiceError:
        try:
            error = json.loads(body).get("error", {})
            code = error.get("code", "service_error")
        except (ValueError, AttributeError):
            code = "service_error"
        message = _ERROR_MESSAGES.get(status, "The service could not complete the request.")
        return ServiceError(status, str(code), message)
