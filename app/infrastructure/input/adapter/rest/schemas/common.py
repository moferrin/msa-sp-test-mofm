"""Strict Pydantic v2 schemas for health probes and cache telemetry."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.model.cache import CacheStats
from app.domain.model.query_result import ReadinessStatus
from app.domain.type.availability_status import CircuitState


class LivenessResponse(BaseModel):
    """Liveness probe response conforming to openapi/openapi.yaml."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"


class ProviderHealthResponse(BaseModel):
    """Per-provider health and circuit breaker snapshot."""

    model_config = ConfigDict(extra="forbid")

    provider_id: str
    healthy: bool
    circuit_state: CircuitState
    detail: str


class ReadinessResponse(BaseModel):
    """Aggregated readiness probe response across catalog, cache, and providers."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "degraded", "unready"]
    ready: bool
    catalog_ready: bool
    cache_ready: bool
    providers: list[ProviderHealthResponse]


class CacheStatsResponse(BaseModel):
    """Cache telemetry counters matching CacheStatsResponse in openapi/openapi.yaml."""

    model_config = ConfigDict(extra="forbid")

    hits: int = Field(ge=0)
    misses: int = Field(ge=0)
    evictions: int = Field(ge=0)
    entries: int = Field(ge=0)
    hit_rate: float = Field(ge=0.0, le=1.0)


def to_readiness_response(readiness: ReadinessStatus) -> ReadinessResponse:
    """Map domain ReadinessStatus to REST ReadinessResponse."""
    normalized_status: Literal["ready", "degraded", "unready"]
    if readiness.status == "ready":
        normalized_status = "ready"
    elif readiness.status == "degraded":
        normalized_status = "degraded"
    else:
        normalized_status = "unready"

    return ReadinessResponse(
        status=normalized_status,
        ready=readiness.ready,
        catalog_ready=readiness.catalog_ready,
        cache_ready=readiness.cache_ready,
        providers=[
            ProviderHealthResponse(
                provider_id=provider.provider_id,
                healthy=provider.healthy,
                circuit_state=provider.circuit_state,
                detail=provider.detail,
            )
            for provider in readiness.providers
        ],
    )


def to_cache_stats_response(stats: CacheStats) -> CacheStatsResponse:
    """Map domain CacheStats to REST CacheStatsResponse."""
    return CacheStatsResponse(
        hits=stats.hits,
        misses=stats.misses,
        evictions=stats.evictions,
        entries=stats.entries,
        hit_rate=stats.hit_rate,
    )
