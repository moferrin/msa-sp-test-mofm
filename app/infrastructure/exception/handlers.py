"""FastAPI exception handlers mapping domain, validation, and runtime errors to RFC 7807."""

import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain.exception.errors import (
    AllProvidersFailedError,
    BranchNotFoundError,
    InvalidFilterError,
    InvalidQueryDateError,
    RateLimitExceededError,
    UnauthorizedError,
)
from app.infrastructure.config.logging import get_correlation_id, get_logger
from app.infrastructure.exception.problem_details import (
    ValidationErrorItem,
    build_problem_response,
)

_logger = get_logger("exception.handlers")

_HTTP_STATUS_META: dict[int, tuple[str, str]] = {
    400: ("bad-request", "Bad Request"),
    401: ("unauthorized", "Unauthorized"),
    403: ("forbidden", "Forbidden"),
    404: ("not-found", "Resource Not Found"),
    405: ("method-not-allowed", "Method Not Allowed"),
    422: ("validation-error", "Validation Error"),
    429: ("rate-limit-exceeded", "Rate Limit Exceeded"),
    503: ("service-unavailable", "Service Unavailable"),
}


def _resolve_correlation_id(request: Request) -> str:
    state_cid = getattr(request.state, "correlation_id", None)
    if isinstance(state_cid, str) and state_cid:
        return state_cid
    ctx_cid = get_correlation_id()
    if ctx_cid:
        return ctx_cid
    header_cid = request.headers.get("X-Correlation-ID")
    if header_cid and header_cid.strip():
        return header_cid.strip()[:128]
    return str(uuid.uuid4())


def _extract_validation_items(exc: RequestValidationError) -> list[ValidationErrorItem]:
    items: list[ValidationErrorItem] = []
    for raw_error in exc.errors():
        loc = raw_error.get("loc", ())
        cleaned_loc = [
            str(part)
            for part in loc
            if str(part) not in {"query", "path", "header", "body", "cookie"}
        ]
        field = ".".join(cleaned_loc) if cleaned_loc else "request"
        message = str(raw_error.get("msg", "Invalid input value."))
        err_type = str(raw_error["type"]) if "type" in raw_error else None
        items.append(ValidationErrorItem(field=field, message=message, type=err_type))
    return items


def register_exception_handlers(app: FastAPI) -> None:
    """Attach RFC 7807 ProblemDetails handlers to the FastAPI application."""

    @app.exception_handler(UnauthorizedError)
    async def handle_unauthorized(request: Request, exc: UnauthorizedError) -> JSONResponse:
        correlation_id = _resolve_correlation_id(request)
        return build_problem_response(
            error_code=exc.error_code,
            title="Unauthorized",
            status=401,
            detail=exc.message,
            instance=request.url.path,
            correlation_id=correlation_id,
        )

    @app.exception_handler(BranchNotFoundError)
    async def handle_branch_not_found(request: Request, exc: BranchNotFoundError) -> JSONResponse:
        correlation_id = _resolve_correlation_id(request)
        return build_problem_response(
            error_code=exc.error_code,
            title="Branch Not Found",
            status=404,
            detail=exc.message,
            instance=request.url.path,
            correlation_id=correlation_id,
        )

    @app.exception_handler(InvalidQueryDateError)
    async def handle_invalid_date(request: Request, exc: InvalidQueryDateError) -> JSONResponse:
        correlation_id = _resolve_correlation_id(request)
        return build_problem_response(
            error_code=exc.error_code,
            title="Validation Error",
            status=422,
            detail=exc.message,
            instance=request.url.path,
            correlation_id=correlation_id,
            errors=[
                ValidationErrorItem(
                    field=exc.field,
                    message=exc.message,
                    type="date_out_of_range",
                )
            ],
        )

    @app.exception_handler(InvalidFilterError)
    async def handle_invalid_filter(request: Request, exc: InvalidFilterError) -> JSONResponse:
        correlation_id = _resolve_correlation_id(request)
        return build_problem_response(
            error_code=exc.error_code,
            title="Validation Error",
            status=422,
            detail=exc.message,
            instance=request.url.path,
            correlation_id=correlation_id,
            errors=[
                ValidationErrorItem(
                    field=exc.field,
                    message=exc.message,
                    type="invalid_filter",
                )
            ],
        )

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        correlation_id = _resolve_correlation_id(request)
        items = _extract_validation_items(exc)
        field_names = ", ".join(item.field for item in items) if items else "request"
        return build_problem_response(
            error_code="validation-error",
            title="Validation Error",
            status=422,
            detail=f"Request validation failed for: {field_names}.",
            instance=request.url.path,
            correlation_id=correlation_id,
            errors=items,
        )

    @app.exception_handler(RateLimitExceededError)
    async def handle_rate_limit(request: Request, exc: RateLimitExceededError) -> JSONResponse:
        correlation_id = _resolve_correlation_id(request)
        return build_problem_response(
            error_code=exc.error_code,
            title="Rate Limit Exceeded",
            status=429,
            detail=exc.message,
            instance=request.url.path,
            correlation_id=correlation_id,
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )

    @app.exception_handler(AllProvidersFailedError)
    async def handle_all_providers_failed(
        request: Request,
        exc: AllProvidersFailedError,
    ) -> JSONResponse:
        correlation_id = _resolve_correlation_id(request)
        _logger.error(
            "all_providers_failed",
            branch_id=exc.branch_id,
            target_date=exc.target_date.isoformat(),
            failed_providers=[w.provider_id for w in exc.warnings],
            correlation_id=correlation_id,
        )
        return build_problem_response(
            error_code=exc.error_code,
            title="Service Unavailable",
            status=503,
            detail=(
                "All external availability providers are currently unavailable. "
                "Please try again later."
            ),
            instance=request.url.path,
            correlation_id=correlation_id,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        correlation_id = _resolve_correlation_id(request)
        error_code, title = _HTTP_STATUS_META.get(
            exc.status_code,
            ("http-error", "HTTP Error"),
        )
        detail = exc.detail if isinstance(exc.detail, str) else title
        extra_headers: dict[str, str] | None = None
        if exc.headers:
            extra_headers = {str(k): str(v) for k, v in exc.headers.items()}
        return build_problem_response(
            error_code=error_code,
            title=title,
            status=exc.status_code,
            detail=detail,
            instance=request.url.path,
            correlation_id=correlation_id,
            headers=extra_headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(request: Request, exc: Exception) -> JSONResponse:
        correlation_id = _resolve_correlation_id(request)
        _logger.exception(
            "unhandled_server_error",
            path=request.url.path,
            method=request.method,
            error_type=type(exc).__name__,
            correlation_id=correlation_id,
        )
        return build_problem_response(
            error_code="internal-error",
            title="Internal Server Error",
            status=500,
            detail="An unexpected internal error occurred.",
            instance=request.url.path,
            correlation_id=correlation_id,
        )

    # Ensure FastAPI recognizes handlers cleanly (no unused variable warnings).
    _registered: tuple[Any, ...] = (
        handle_unauthorized,
        handle_branch_not_found,
        handle_invalid_date,
        handle_invalid_filter,
        handle_request_validation,
        handle_rate_limit,
        handle_all_providers_failed,
        handle_http_exception,
        handle_unexpected_exception,
    )
    del _registered
