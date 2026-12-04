"""Pure domain layer (Python standard library only)."""

from app.domain.exception.errors import (
    AllProvidersFailedError,
    BranchNotFoundError,
    DomainError,
    InvalidFilterError,
    InvalidQueryDateError,
    ProviderCircuitOpenError,
    ProviderIntegrationError,
    ProviderPayloadError,
    ProvidersUnavailableError,
    ProviderTimeoutError,
    ProviderXmlSecurityError,
    RateLimitExceededError,
    UnauthorizedError,
)
from app.domain.model.availability import (
    AvailabilitySlot,
    BranchAvailability,
    ProviderResult,
    ProviderWarning,
)
from app.domain.model.branch import Branch
from app.domain.model.cache import CacheStats
from app.domain.model.query_result import ProviderHealth, QueryResult, ReadinessStatus
from app.domain.type.availability_status import (
    AvailabilityStatus,
    CircuitState,
    ProviderStatus,
    SlotStatus,
)
from app.domain.type.region import Region
from app.domain.type.service_type import ServiceType

__all__ = [
    "AllProvidersFailedError",
    "AvailabilitySlot",
    "AvailabilityStatus",
    "Branch",
    "BranchAvailability",
    "BranchNotFoundError",
    "CacheStats",
    "CircuitState",
    "DomainError",
    "InvalidFilterError",
    "InvalidQueryDateError",
    "ProviderCircuitOpenError",
    "ProviderHealth",
    "ProviderIntegrationError",
    "ProviderPayloadError",
    "ProviderResult",
    "ProviderStatus",
    "ProviderTimeoutError",
    "ProviderWarning",
    "ProviderXmlSecurityError",
    "ProvidersUnavailableError",
    "QueryResult",
    "RateLimitExceededError",
    "ReadinessStatus",
    "Region",
    "ServiceType",
    "SlotStatus",
    "UnauthorizedError",
]
