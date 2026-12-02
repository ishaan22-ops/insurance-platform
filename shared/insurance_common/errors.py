"""Domain error hierarchy and the uniform error envelope (AR-11)."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from insurance_common.logging import get_correlation_id

logger = logging.getLogger(__name__)


class DomainError(Exception):
    status_code = 400
    default_code = "BAD_REQUEST"

    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code


class AuthenticationError(DomainError):
    status_code = 401
    default_code = "AUTHENTICATION_REQUIRED"


class ForbiddenError(DomainError):
    status_code = 403
    default_code = "FORBIDDEN"


class NotFoundError(DomainError):
    status_code = 404
    default_code = "NOT_FOUND"


class ConflictError(DomainError):
    status_code = 409
    default_code = "CONFLICT"


class BusinessRuleViolation(DomainError):
    status_code = 422
    default_code = "BUSINESS_RULE_VIOLATION"


class ServiceUnavailableError(DomainError):
    """A dependency could not answer in time (AR-05)."""

    status_code = 503
    default_code = "SERVICE_UNAVAILABLE"


def error_body(code: str, message: str, details: list[dict] | None = None) -> dict:
    error: dict[str, object] = {
        "code": code,
        "message": message,
        "correlation_id": get_correlation_id(),
    }
    if details:
        error["details"] = details
    return {"error": error}


async def _domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
    return JSONResponse(error_body(exc.code, exc.message), exc.status_code, headers=headers)


async def _validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Echo field locations and messages only, never the submitted input (may hold passwords/PII).
    details = [
        {"field": ".".join(str(p) for p in err["loc"] if p != "body"), "message": err["msg"]}
        for err in exc.errors()
    ]
    return JSONResponse(error_body("VALIDATION_ERROR", "Request validation failed", details), 422)


async def _http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
    code = codes.get(exc.status_code, "HTTP_ERROR")
    return JSONResponse(error_body(code, str(exc.detail)), exc.status_code)


async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error", extra={"path": request.url.path})
    return JSONResponse(error_body("INTERNAL_ERROR", "An unexpected error occurred"), 500)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
    app.add_exception_handler(Exception, _unhandled_handler)
