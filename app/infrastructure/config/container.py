"""Dependency injection container wiring adapters and application services."""

from dataclasses import dataclass

import httpx

from app.application.port.output.availability_provider import AvailabilityProviderPort
from app.application.service.availability_service import AvailabilityService
from app.application.service.branch_directory_service import BranchDirectoryService
from app.application.service.observability_service import ObservabilityService
from app.infrastructure.config.settings import Settings
from app.infrastructure.output.adapter.cache.memory_cache import MemoryCacheAdapter
from app.infrastructure.output.adapter.provider.circuit_breaker import CircuitBreaker
from app.infrastructure.output.adapter.provider.provider_a_adapter import ProviderAAdapter
from app.infrastructure.output.adapter.provider.provider_b_adapter import ProviderBAdapter
from app.infrastructure.output.adapter.provider.provider_c_adapter import ProviderCAdapter
from app.infrastructure.output.adapter.repository.in_memory_branch_repository import (
    InMemoryBranchRepository,
)


@dataclass(slots=True)
class AppContainer:
    """Holds application services, output adapters, and shared I/O clients."""

    settings: Settings
    http_client: httpx.AsyncClient
    owns_http_client: bool
    branch_repository: InMemoryBranchRepository
    cache: MemoryCacheAdapter
    providers: tuple[AvailabilityProviderPort, ...]
    availability_service: AvailabilityService
    branch_directory_service: BranchDirectoryService
    observability_service: ObservabilityService

    async def aclose(self) -> None:
        """Release owned asynchronous resources cleanly on application shutdown."""
        if self.owns_http_client and not self.http_client.is_closed:
            await self.http_client.aclose()


def build_container(
    settings: Settings,
    *,
    http_client: httpx.AsyncClient | None = None,
    branch_repository: InMemoryBranchRepository | None = None,
    cache: MemoryCacheAdapter | None = None,
    providers: tuple[AvailabilityProviderPort, ...] | None = None,
) -> AppContainer:
    """Construct and wire all output adapters and application services."""
    owns_client = http_client is None
    shared_client = http_client or httpx.AsyncClient(
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
        follow_redirects=False,
    )

    repo = branch_repository or InMemoryBranchRepository()
    cache_adapter = cache or MemoryCacheAdapter(max_entries=settings.cache_max_entries)

    if providers is None:
        cb_kwargs = {
            "failure_threshold": settings.provider_cb_failure_threshold,
            "recovery_timeout_seconds": settings.provider_cb_recovery_timeout_seconds,
        }
        common_provider_kwargs = {
            "http_client": shared_client,
            "connect_timeout_seconds": settings.provider_connect_timeout_seconds,
            "read_timeout_seconds": settings.provider_read_timeout_seconds,
            "retry_max_attempts": settings.provider_retry_max_attempts,
            "retry_base_delay_seconds": settings.provider_retry_base_delay_seconds,
            "retry_max_delay_seconds": settings.provider_retry_max_delay_seconds,
        }
        configured_providers: tuple[AvailabilityProviderPort, ...] = (
            ProviderAAdapter(
                base_url=settings.provider_a_base_url,
                circuit_breaker=CircuitBreaker(provider_id="provider-a", **cb_kwargs),
                **common_provider_kwargs,
            ),
            ProviderBAdapter(
                base_url=settings.provider_b_base_url,
                circuit_breaker=CircuitBreaker(provider_id="provider-b", **cb_kwargs),
                **common_provider_kwargs,
            ),
            ProviderCAdapter(
                base_url=settings.provider_c_base_url,
                circuit_breaker=CircuitBreaker(provider_id="provider-c", **cb_kwargs),
                **common_provider_kwargs,
            ),
        )
    else:
        configured_providers = providers

    availability_service = AvailabilityService(
        branch_repository=repo,
        providers=configured_providers,
        cache=cache_adapter,
        cache_ttl_seconds=settings.cache_availability_ttl_seconds,
        max_booking_horizon_days=settings.max_booking_horizon_days,
    )
    branch_directory_service = BranchDirectoryService(
        branch_repository=repo,
        cache=cache_adapter,
        cache_ttl_seconds=settings.cache_branch_ttl_seconds,
    )
    observability_service = ObservabilityService(
        branch_repository=repo,
        providers=configured_providers,
        cache=cache_adapter,
    )

    return AppContainer(
        settings=settings,
        http_client=shared_client,
        owns_http_client=owns_client,
        branch_repository=repo,
        cache=cache_adapter,
        providers=configured_providers,
        availability_service=availability_service,
        branch_directory_service=branch_directory_service,
        observability_service=observability_service,
    )
