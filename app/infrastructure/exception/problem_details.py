"""RFC 7807 ProblemDetails schema and sanitized response builder."""

from collections.abc import Mapping, Sequence

from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

PROBLEM_JSON_MEDIA_TYPE = "application/problem+json"
ERROR_URN_PREFIX = "urn:pichincha:error:"


class ValidationErrorItem(BaseModel):
    """Field-level validation error entry included on HTTP 422 responses."""

    model_config = ConfigDict(extra="forbid")

    field: str
    message: str
    type: str | None = None


class ProblemDetails(BaseModel):
    """RFC 7807 ProblemDetails payload matching openapi/openapi.yaml."""

    model_config = ConfigDict(extra="forbid")

    type: str
    title: str
    status: int
    detail: str
    instance: str
    correlation_id: str
    errors: list[ValidationErrorItem] | None = None


def build_problem_response(
    *,
    error_code: str,
    title: str,
    status: int,
    detail: str,
    instance: str,
    correlation_id: str,
    errors: Sequence[ValidationErrorItem] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build a sanitized application/problem+json response."""
    problem_type = (
        error_code if error_code.startswith("urn:") else f"{ERROR_URN_PREFIX}{error_code}"
    )
    payload = ProblemDetails(
        type=problem_type,
        title=title,
        status=status,
        detail=detail,
        instance=instance,
        correlation_id=correlation_id,
        errors=list(errors) if errors else None,
    )
    response_headers: dict[str, str] = {
        "X-Correlation-ID": correlation_id,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
        "Content-Security-Policy": "default-src 'none'",
        "Cache-Control": "no-store",
    }
    if headers:
        response_headers.update(headers)
    return JSONResponse(
        status_code=status,
        content=payload.model_dump(mode="json", exclude_none=True),
        media_type=PROBLEM_JSON_MEDIA_TYPE,
        headers=response_headers,
    )
