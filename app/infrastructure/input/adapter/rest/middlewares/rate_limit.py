"""Pure ASGI sliding-window per-client rate limiter emitting RFC 7807 429 responses."""

import asyncio
import hashlib
import math
import time
import uuid
from collections import deque
from collections.abc import Callable

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.infrastructure.config.logging import get_correlation_id
from app.infrastructure.exception.problem_details import build_problem_response

_EXEMPT_PREFIXES: tuple[str, ...] = ("/health/", "/docs", "/redoc", "/openapi.json")


class RateLimitMiddleware:
    """Enforces configurable per-client sliding-window request quotas on business endpoints."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_requests: int = 60,
        window_seconds: int = 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self._max_requests = max(1, max_requests)
        self._window_seconds = max(1, window_seconds)
        self._clock = clock
        self._lock = asyncio.Lock()
        self._buckets: dict[str, deque[float]] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        if any(path.startswith(prefix) for prefix in _EXEMPT_PREFIXES):
            await self.app(scope, receive, send)
            return

        client_key = self._extract_client_key(scope)
        allowed, retry_after = await self._check_quota(client_key)
        if allowed:
            await self.app(scope, receive, send)
            return

        correlation_id = self._resolve_correlation_id(scope)
        response = build_problem_response(
            error_code="rate-limit-exceeded",
            title="Rate Limit Exceeded",
            status=429,
            detail=(
                f"Client exceeded the rate limit of {self._max_requests} requests "
                f"per {self._window_seconds} seconds."
            ),
            instance=path,
            correlation_id=correlation_id,
            headers={"Retry-After": str(retry_after)},
        )
        await response(scope, receive, send)

    async def _check_quota(self, client_key: str) -> tuple[bool, int]:
        now = self._clock()
        cutoff = now - self._window_seconds
        async with self._lock:
            bucket = self._buckets.get(client_key)
            if bucket is None:
                bucket = deque()
                self._buckets[client_key] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self._max_requests:
                oldest = bucket[0]
                retry_after = max(1, math.ceil(self._window_seconds - (now - oldest)))
                return False, retry_after

            bucket.append(now)
            return True, 0

    @staticmethod
    def _extract_client_key(scope: Scope) -> str:
        headers = Headers(scope=scope)
        raw_api_key = (headers.get("x-api-key") or "").strip()
        if raw_api_key:
            digest = hashlib.sha256(raw_api_key.encode("utf-8")).hexdigest()[:16]
            return f"key:{digest}"

        client = scope.get("client")
        client_host = client[0] if client and len(client) > 0 else "unknown"
        return f"ip:{client_host}"

    @staticmethod
    def _resolve_correlation_id(scope: Scope) -> str:
        state = scope.get("state")
        if isinstance(state, dict):
            state_cid = state.get("correlation_id")
            if isinstance(state_cid, str) and state_cid:
                return state_cid
        ctx_cid = get_correlation_id()
        if ctx_cid:
            return ctx_cid
        return str(uuid.uuid4())
