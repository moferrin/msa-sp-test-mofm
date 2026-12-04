"""Pure ASGI middleware propagating X-Correlation-ID and measuring X-Response-Time-Ms."""

import time
import uuid

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.infrastructure.config.logging import (
    get_logger,
    reset_correlation_id,
    set_correlation_id,
)

_logger = get_logger("http.access")


class CorrelationMiddleware:
    """Propagates X-Correlation-ID end-to-end and attaches X-Response-Time-Ms on all responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        incoming_cid = (headers.get("x-correlation-id") or "").strip()
        correlation_id = incoming_cid[:128] if incoming_cid else str(uuid.uuid4())

        state = scope.setdefault("state", {})
        state["correlation_id"] = correlation_id

        token = set_correlation_id(correlation_id)
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(correlation_id=correlation_id)

        started_at = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                elapsed_ms = (time.perf_counter() - started_at) * 1000.0
                mutable_headers = MutableHeaders(scope=message)
                mutable_headers["X-Correlation-ID"] = correlation_id
                mutable_headers["X-Response-Time-Ms"] = f"{elapsed_ms:.2f}"
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
            _logger.info(
                "http_request_completed",
                method=scope.get("method", "UNKNOWN"),
                path=scope.get("path", ""),
                status_code=status_code,
                duration_ms=elapsed_ms,
                correlation_id=correlation_id,
            )
            structlog.contextvars.clear_contextvars()
            reset_correlation_id(token)
