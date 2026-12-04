"""Constant-time X-API-Key authentication dependency."""

import hmac

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader

from app.domain.exception.errors import UnauthorizedError

api_key_header_scheme = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="Pre-shared API key validated using constant-time comparison.",
)


def _constant_time_key_match(provided_key: str, allowed_keys: tuple[str, ...]) -> bool:
    """Compare provided_key against every configured key in constant time."""
    if not provided_key or not allowed_keys:
        return False
    provided_bytes = provided_key.encode("utf-8")
    matched = False
    for candidate in allowed_keys:
        if hmac.compare_digest(provided_bytes, candidate.encode("utf-8")):
            matched = True
    return matched


async def verify_api_key(
    request: Request,
    provided_key: str | None = Depends(api_key_header_scheme),
) -> str:
    """Validate X-API-Key header using constant-time comparison or raise UnauthorizedError."""
    settings = getattr(request.app.state, "settings", None)
    allowed_keys: tuple[str, ...] = settings.api_key_list if settings is not None else ()
    if not provided_key or not _constant_time_key_match(provided_key.strip(), allowed_keys):
        raise UnauthorizedError("Missing or invalid API key.")
    return "authenticated"
