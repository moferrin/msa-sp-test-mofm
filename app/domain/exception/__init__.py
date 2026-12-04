"""Domain and integration exception definitions."""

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

__all__ = [
    "AllProvidersFailedError",
    "BranchNotFoundError",
    "DomainError",
    "InvalidFilterError",
    "InvalidQueryDateError",
    "ProviderCircuitOpenError",
    "ProviderIntegrationError",
    "ProviderPayloadError",
    "ProviderTimeoutError",
    "ProviderXmlSecurityError",
    "ProvidersUnavailableError",
    "RateLimitExceededError",
    "UnauthorizedError",
]
