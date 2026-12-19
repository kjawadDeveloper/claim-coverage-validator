from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from claim_validator.api.errors import ApiError
from claim_validator.api.responses import ClaimCreated, PolicyCreated, ValidateRequest
from claim_validator.documents import (
    DocumentError,
    ReadResult,
    UnsupportedMediaTypeError,
    read_document,
)
from claim_validator.ingestion.service import IngestionService
from claim_validator.ingestion.validation import InputError
from claim_validator.pipeline import RecordNotFoundError, ValidationPipeline
from claim_validator.schemas import CoverageDecision


def _read(content_type: str | None, body: bytes) -> ReadResult:
    try:
        return read_document(content_type, body)
    except UnsupportedMediaTypeError as error:
        raise ApiError(415, "unsupported_media_type", str(error)) from error
    except DocumentError as error:
        raise ApiError(422, "invalid_input", str(error)) from error


def build_router(ingestion: IngestionService, pipeline: ValidationPipeline) -> APIRouter:
    router = APIRouter()

    def ingest_policy(content_type: str | None, body: bytes, filename: str | None) -> PolicyCreated:
        document = _read(content_type, body)
        try:
            return PolicyCreated.from_policy(ingestion.ingest_policy(document, filename=filename))
        except InputError as error:
            raise ApiError(422, "invalid_input", str(error)) from error

    def ingest_claim(content_type: str | None, body: bytes, filename: str | None) -> ClaimCreated:
        document = _read(content_type, body)
        try:
            return ClaimCreated.from_claim(ingestion.ingest_claim(document, filename=filename))
        except InputError as error:
            raise ApiError(422, "invalid_input", str(error)) from error

    @router.post("/policies", status_code=201, response_model=PolicyCreated)
    async def post_policy(request: Request) -> PolicyCreated:
        body = await request.body()
        return await run_in_threadpool(
            ingest_policy,
            request.headers.get("content-type"),
            body,
            request.headers.get("x-filename"),
        )

    @router.post("/claims", status_code=201, response_model=ClaimCreated)
    async def post_claim(request: Request) -> ClaimCreated:
        body = await request.body()
        return await run_in_threadpool(
            ingest_claim,
            request.headers.get("content-type"),
            body,
            request.headers.get("x-filename"),
        )

    @router.post("/validate", response_model=CoverageDecision)
    def post_validate(request: ValidateRequest) -> CoverageDecision:
        try:
            return pipeline.validate(request.claim_id, request.policy_id)
        except RecordNotFoundError as error:
            raise ApiError(404, f"{error.kind}_not_found", str(error)) from error

    return router
