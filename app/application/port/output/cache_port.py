"""Outbound port for TTL Cache-Aside storage with per-key singleflight coalescing."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol, TypeVar

from app.domain.model.cache import CacheStats

T = TypeVar("T")


def _always_cache(_value: Any) -> bool:
    return True


class CachePort(Protocol):
    """Asynchronous TTL cache port supporting Cache-Aside and singleflight."""

    async def get(self, key: str) -> tuple[Any, int] | None:
        """Return (value, remaining_ttl_seconds) if present and unexpired, else None."""
        ...

    async def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        """Store a value under key for ttl_seconds."""
        ...

    async def get_or_load(
        self,
        key: str,
        ttl_seconds: int,
        loader: Callable[[], Awaitable[T]],
        should_cache: Callable[[T], bool] = _always_cache,
    ) -> tuple[T, bool, int]:
        """Return (value, cache_hit, effective_ttl_seconds) using per-key singleflight.

        When should_cache(value) is False, the loaded value is returned uncached
        with cache_hit=False and effective_ttl_seconds=0.
        """
        ...

    def stats(self) -> CacheStats:
        """Return current cache telemetry counters."""
        ...
