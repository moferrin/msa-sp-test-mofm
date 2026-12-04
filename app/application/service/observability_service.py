"""Health readiness evaluation and cache telemetry application service."""

import asyncio
from collections.abc import Sequence

from app.application.port.output.availability_provider import AvailabilityProviderPort
from app.application.port.output.branch_repository import BranchRepositoryPort
from app.application.port.output.cache_port import CachePort
from app.domain.model.cache import CacheStats
from app.domain.model.query_result import ProviderHealth, ReadinessStatus
from app.domain.type.availability_status import CircuitState


class ObservabilityService:
    """Provides readiness checks across dependencies and cache statistics."""

    def __init__(
        self,
        *,
        branch_repository: BranchRepositoryPort,
        providers: Sequence[AvailabilityProviderPort],
        cache: CachePort,
    ) -> None:
        self._branch_repository = branch_repository
        self._providers = tuple(providers)
        self._cache = cache

    def get_stats(self) -> CacheStats:
        """Return current cache telemetry snapshot."""
        return self._cache.stats()

    async def check_readiness(self) -> ReadinessStatus:
        """Inspect branch catalog, cache, and per-provider circuit health."""
        catalog_ready = await self._check_catalog()
        cache_ready = self._check_cache()
        provider_statuses = tuple(
            await asyncio.gather(*(self._check_provider(p) for p in self._providers))
        )

        all_circuits_open = bool(provider_statuses) and all(
            status.circuit_state == CircuitState.OPEN for status in provider_statuses
        )
        any_provider_healthy = any(status.healthy for status in provider_statuses)
        all_providers_healthy = bool(provider_statuses) and all(
            status.healthy for status in provider_statuses
        )

        if (
            not catalog_ready
            or not cache_ready
            or not provider_statuses
            or all_circuits_open
            or not any_provider_healthy
        ):
            ready = False
            overall_status = "unready"
        elif all_providers_healthy:
            ready = True
            overall_status = "ready"
        else:
            ready = True
            overall_status = "degraded"

        return ReadinessStatus(
            ready=ready,
            status=overall_status,
            catalog_ready=catalog_ready,
            cache_ready=cache_ready,
            providers=provider_statuses,
        )

    async def _check_catalog(self) -> bool:
        try:
            branches = await self._branch_repository.find_all()
            return any(branch.enabled for branch in branches)
        except Exception:
            return False

    def _check_cache(self) -> bool:
        try:
            self._cache.stats()
            return True
        except Exception:
            return False

    @staticmethod
    async def _check_provider(provider: AvailabilityProviderPort) -> ProviderHealth:
        state = provider.circuit_state
        if state == CircuitState.OPEN:
            return ProviderHealth(
                provider_id=provider.provider_id,
                healthy=False,
                circuit_state=state,
                detail="Circuit breaker is OPEN; skipping network probe.",
            )

        try:
            healthy = await provider.check_health()
        except Exception as exc:
            return ProviderHealth(
                provider_id=provider.provider_id,
                healthy=False,
                circuit_state=provider.circuit_state,
                detail=str(exc) or "Provider health probe failed.",
            )

        return ProviderHealth(
            provider_id=provider.provider_id,
            healthy=healthy,
            circuit_state=provider.circuit_state,
            detail="OK" if healthy else "Provider health probe reported unhealthy.",
        )
