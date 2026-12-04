"""Outbound port for external availability providers."""

from datetime import date
from typing import Protocol

from app.domain.model.availability import ProviderResult
from app.domain.type.availability_status import CircuitState
from app.domain.type.service_type import ServiceType


class AvailabilityProviderPort(Protocol):
    """Contract implemented by each external availability provider adapter."""

    @property
    def provider_id(self) -> str:
        """Stable identifier for this external provider."""
        ...

    @property
    def circuit_state(self) -> CircuitState:
        """Current state of this provider's circuit breaker."""
        ...

    async def fetch_availability(
        self,
        branch_id: str,
        target_date: date,
        service_type: ServiceType | None = None,
    ) -> ProviderResult:
        """Fetch and normalize availability slots from the upstream provider."""
        ...

    async def check_health(self) -> bool:
        """Return True if the upstream provider is currently reachable and healthy."""
        ...
