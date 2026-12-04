"""In-memory TTL Cache-Aside adapter with per-key asyncio.Lock singleflight."""

import asyncio
import math
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from app.domain.model.cache import CacheStats

T = TypeVar("T")


def _always_cache(_value: Any) -> bool:
    return True


@dataclass(slots=True)
class _CacheEntry:
    value: Any
    expires_at: float


class MemoryCacheAdapter:
    """Thread/async-safe monotonic TTL cache implementing CachePort with per-key singleflight."""

    def __init__(
        self,
        *,
        max_entries: int = 1024,
        clock: Callable[[], float] = time.monotonic,
        backend: str = "memory",
    ) -> None:
        self._max_entries = max(1, max_entries)
        self._clock = clock
        self._backend = backend
        self._store: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._key_locks: dict[str, asyncio.Lock] = {}
        self._key_waiters: dict[str, int] = {}
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    @property
    def backend(self) -> str:
        """Identifier of the active cache backend."""
        return self._backend

    async def get(self, key: str) -> tuple[Any, int] | None:
        """Return (value, remaining_ttl_seconds) if present and unexpired, else None."""
        now = self._clock()
        entry = self._store.get(key)
        if entry is None:
            self._misses += 1
            return None

        if entry.expires_at <= now:
            self._store.pop(key, None)
            self._evictions += 1
            self._misses += 1
            return None

        self._store.move_to_end(key)
        self._hits += 1
        remaining = max(1, math.ceil(entry.expires_at - now))
        return entry.value, remaining

    async def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        """Store a value under key for ttl_seconds (no-op when ttl_seconds <= 0)."""
        if ttl_seconds <= 0:
            return
        self._put_entry(key, value, ttl_seconds)

    async def get_or_load(
        self,
        key: str,
        ttl_seconds: int,
        loader: Callable[[], Awaitable[T]],
        should_cache: Callable[[T], bool] = _always_cache,
    ) -> tuple[T, bool, int]:
        """Return (value, cache_hit, effective_ttl_seconds) with per-key singleflight."""
        fast_hit = self._peek_unexpired(key)
        if fast_hit is not None:
            self._hits += 1
            return fast_hit[0], True, fast_hit[1]

        lock = self._acquire_key_lock_ref(key)
        try:
            async with lock:
                second_hit = self._peek_unexpired(key)
                if second_hit is not None:
                    self._hits += 1
                    return second_hit[0], True, second_hit[1]

                self._misses += 1
                value = await loader()

                if ttl_seconds > 0 and should_cache(value):
                    self._put_entry(key, value, ttl_seconds)
                    return value, False, ttl_seconds
                return value, False, 0
        finally:
            self._release_key_lock_ref(key)

    async def delete(self, key: str) -> bool:
        """Remove a single entry if present."""
        removed = self._store.pop(key, None) is not None
        if removed:
            self._evictions += 1
        return removed

    async def delete_by_prefix(self, prefix: str) -> int:
        """Invalidate all entries whose key starts with prefix."""
        matching = [key for key in self._store if key.startswith(prefix)]
        for key in matching:
            self._store.pop(key, None)
        self._evictions += len(matching)
        return len(matching)

    async def clear(self) -> int:
        """Remove all entries from the cache and return the count cleared."""
        count = len(self._store)
        self._store.clear()
        self._evictions += count
        return count

    def stats(self) -> CacheStats:
        """Return current cache telemetry counters after purging expired keys."""
        self._purge_expired()
        return CacheStats(
            hits=self._hits,
            misses=self._misses,
            evictions=self._evictions,
            entries=len(self._store),
        )

    def _peek_unexpired(self, key: str) -> tuple[Any, int] | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        now = self._clock()
        if entry.expires_at <= now:
            self._store.pop(key, None)
            self._evictions += 1
            return None
        self._store.move_to_end(key)
        remaining = max(1, math.ceil(entry.expires_at - now))
        return entry.value, remaining

    def _put_entry(self, key: str, value: Any, ttl_seconds: int) -> None:
        self._purge_expired()
        expires_at = self._clock() + ttl_seconds
        if key in self._store:
            self._store[key] = _CacheEntry(value=value, expires_at=expires_at)
            self._store.move_to_end(key)
            return

        while len(self._store) >= self._max_entries:
            self._store.popitem(last=False)
            self._evictions += 1

        self._store[key] = _CacheEntry(value=value, expires_at=expires_at)

    def _purge_expired(self) -> None:
        now = self._clock()
        expired_keys = [key for key, entry in self._store.items() if entry.expires_at <= now]
        for key in expired_keys:
            self._store.pop(key, None)
        self._evictions += len(expired_keys)

    def _acquire_key_lock_ref(self, key: str) -> asyncio.Lock:
        lock = self._key_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._key_locks[key] = lock
            self._key_waiters[key] = 0
        self._key_waiters[key] += 1
        return lock

    def _release_key_lock_ref(self, key: str) -> None:
        remaining = self._key_waiters.get(key, 1) - 1
        if remaining <= 0:
            self._key_waiters.pop(key, None)
            self._key_locks.pop(key, None)
        else:
            self._key_waiters[key] = remaining
