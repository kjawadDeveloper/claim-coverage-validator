from fastapi import FastAPI
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from claim_validator.api.errors import error_response, register_error_handlers
from claim_validator.api.routes import build_router
from claim_validator.config import Settings
from claim_validator.ingestion.service import IngestionService
from claim_validator.pipeline import ValidationPipeline
from claim_validator.reasoning.base import CoverageReasoner
from claim_validator.selection import AllClausesSelector
from claim_validator.storage import Repository

MAX_BODY_BYTES = 5 * 1024 * 1024


class _BodyTooLargeError(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and int(declared) > self._max_bytes:
            await self._reject(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self._max_bytes:
                    raise _BodyTooLargeError
            return message

        try:
            await self._app(scope, limited_receive, send)
        except _BodyTooLargeError:
            await self._reject(scope, receive, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = error_response(
            413, "payload_too_large", f"The request body exceeds {self._max_bytes} bytes."
        )
        await response(scope, receive, send)


def create_app(
    repository: Repository,
    reasoner: CoverageReasoner,
    settings: Settings,
    max_body_bytes: int = MAX_BODY_BYTES,
) -> FastAPI:
    app = FastAPI(title="Claim Coverage Validator", version="1.0.0", docs_url=None, redoc_url=None)
    app.state.repository = repository
    app.state.reasoner = reasoner
    app.state.settings = settings
    app.add_middleware(BodyLimitMiddleware, max_bytes=max_body_bytes)
    register_error_handlers(app)
    ingestion = IngestionService(repository, reasoner, debug_documents=settings.debug_documents)
    pipeline = ValidationPipeline(
        repository,
        reasoner,
        AllClausesSelector(),
        ingestion,
        debug_documents=settings.debug_documents,
    )
    app.include_router(build_router(ingestion, pipeline))
    return app
