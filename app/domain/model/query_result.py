"""Query result envelope and service readiness domain models."""

from dataclasses import dataclass

from app.domain.type.availability_status import CircuitState


@dataclass(frozen=True, slots=True)
class QueryResult[T]:
    """Application query response wrapped with cache diagnostic metadata."""

    data: T
    cache_hit: bool
    cache_ttl: int
    cache_key: str = ""


@dataclass(frozen=True, slots=True)
class ProviderHealth:
    """Health and circuit breaker status for an external availability provider."""

    provider_id: str
    healthy: bool
    circuit_state: CircuitState
    detail: str = ""


@dataclass(frozen=True, slots=True)
class ReadinessStatus:
    """Aggregated readiness probe status across catalog, cache, and providers."""

    ready: bool
    status: str
    catalog_ready: bool
    cache_ready: bool
    providers: tuple[ProviderHealth, ...]
