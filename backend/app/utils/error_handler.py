"""Domain exceptions and centralized FastAPI error handlers."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend.app.utils.logging import get_logger, request_id_ctx

logger = get_logger("errors")


class RevenuePulseError(Exception):
    """Base exception for RevenuePulse domain errors."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class DatabaseUnavailableError(RevenuePulseError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "DATABASE_UNAVAILABLE"


class UnsafeSQLError(RevenuePulseError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "UNSAFE_SQL_REJECTED"


class QueryExecutionError(RevenuePulseError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "QUERY_EXECUTION_ERROR"


class LLMServiceUnavailableError(RevenuePulseError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "LLM_UNAVAILABLE"


class DataNotFoundError(RevenuePulseError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "NOT_FOUND"


class ETLValidationError(RevenuePulseError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "ETL_VALIDATION_ERROR"


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI app."""

    @app.exception_handler(RevenuePulseError)
    async def handle_domain_error(request: Request, exc: RevenuePulseError) -> JSONResponse:
        req_id = request_id_ctx.get("-")
        logger.warning(
            "Domain error %s (%s) on %s: %s",
            exc.error_code,
            exc.status_code,
            request.url.path,
            exc.message,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": exc.error_code,
                "message": exc.message,
                "details": exc.details,
                "request_id": req_id,
            },
        )

    @app.exception_handler(ValidationError)
    async def handle_pydantic_error(request: Request, exc: ValidationError) -> JSONResponse:
        req_id = request_id_ctx.get("-")
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error": "VALIDATION_ERROR",
                "message": "Input validation failed.",
                "details": {"errors": exc.errors()},
                "request_id": req_id,
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        req_id = request_id_ctx.get("-")
        logger.exception("Unhandled error on %s: %s", request.url.path, exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected internal error occurred.",
                "details": {},
                "request_id": req_id,
            },
        )
