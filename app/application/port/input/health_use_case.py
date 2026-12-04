"""Inbound ports for service readiness probes and cache telemetry."""

from typing import Protocol

from app.domain.model.cache import CacheStats
from app.domain.model.query_result import ReadinessStatus


class HealthCheckUseCase(Protocol):
    """Evaluate readiness of catalog, cache, and external provider circuits."""

    async def check_readiness(self) -> ReadinessStatus:
        """Return aggregated dependency readiness status."""
        ...


class CacheStatsUseCase(Protocol):
    """Retrieve current cache hit, miss, eviction, and entry counters."""

    def get_stats(self) -> CacheStats:
        """Return an immutable CacheStats snapshot."""
        ...
