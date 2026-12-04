"""Pure domain and provider integration exceptions."""

from datetime import date

from app.domain.model.availability import ProviderWarning


class DomainError(Exception):
    """Base exception for all domain-level errors."""

    error_code: str = "domain-error"

    def __init__(self, message: str, *, error_code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if error_code is not None:
            self.error_code = error_code


class BranchNotFoundError(DomainError):
    """Raised when a requested branch does not exist or is disabled."""

    error_code: str = "branch-not-found"

    def __init__(self, branch_id: str) -> None:
        self.branch_id = branch_id
        super().__init__(f"Branch '{branch_id}' does not exist or is disabled.")


class InvalidQueryDateError(DomainError):
    """Raised when a requested availability date falls outside allowed bounds."""

    error_code: str = "validation-error"

    def __init__(
        self,
        *,
        target_date: date,
        min_date: date,
        max_date: date,
        field: str = "date",
        message: str | None = None,
    ) -> None:
        self.field = field
        self.target_date = target_date
        self.min_date = min_date
        self.max_date = max_date
        detail = message or (
            f"Date '{target_date.isoformat()}' is out of allowed range "
            f"[{min_date.isoformat()}, {max_date.isoformat()}]."
        )
        super().__init__(detail)


class InvalidFilterError(DomainError):
    """Raised when a directory filter value is invalid."""

    error_code: str = "validation-error"

    def __init__(self, *, field: str, value: str, message: str | None = None) -> None:
        self.field = field
        self.value = value
        detail = message or f"Invalid value '{value}' for filter '{field}'."
        super().__init__(detail)


class AllProvidersFailedError(DomainError):
    """Raised when every configured availability provider fails or is circuit-open."""

    error_code: str = "service-unavailable"

    def __init__(
        self,
        *,
        branch_id: str,
        target_date: date,
        warnings: tuple[ProviderWarning, ...] = (),
        message: str | None = None,
    ) -> None:
        self.branch_id = branch_id
        self.target_date = target_date
        self.warnings = warnings
        detail = message or (
            f"All availability providers failed for branch '{branch_id}' "
            f"on '{target_date.isoformat()}'."
        )
        super().__init__(detail)


ProvidersUnavailableError = AllProvidersFailedError


class ProviderIntegrationError(DomainError):
    """Base error raised by provider adapters during external communication or parsing."""

    error_code: str = "provider-error"

    def __init__(
        self,
        *,
        provider_id: str,
        reason: str,
        retryable: bool = False,
    ) -> None:
        self.provider_id = provider_id
        self.reason = reason
        self.retryable = retryable
        super().__init__(f"Provider '{provider_id}' error: {reason}")


class ProviderTimeoutError(ProviderIntegrationError):
    """Raised when an external provider call exceeds its configured timeout."""

    error_code: str = "provider-timeout"

    def __init__(self, *, provider_id: str, reason: str = "Request timed out") -> None:
        super().__init__(provider_id=provider_id, reason=reason, retryable=True)


class ProviderCircuitOpenError(ProviderIntegrationError):
    """Raised when a provider circuit breaker is open and rejects calls fast."""

    error_code: str = "provider-circuit-open"

    def __init__(self, *, provider_id: str, reason: str = "Circuit breaker is OPEN") -> None:
        super().__init__(provider_id=provider_id, reason=reason, retryable=False)


class ProviderXmlSecurityError(ProviderIntegrationError):
    """Raised when XML payload violates XXE/DTD security defenses."""

    error_code: str = "provider-xml-security-error"

    def __init__(
        self,
        *,
        provider_id: str,
        reason: str = "Forbidden XML construct detected",
    ) -> None:
        super().__init__(provider_id=provider_id, reason=reason, retryable=False)


class ProviderPayloadError(ProviderIntegrationError):
    """Raised when an external provider returns malformed or unexpected payloads."""

    error_code: str = "provider-payload-error"

    def __init__(self, *, provider_id: str, reason: str = "Malformed provider payload") -> None:
        super().__init__(provider_id=provider_id, reason=reason, retryable=False)


class UnauthorizedError(DomainError):
    """Raised when API key authentication fails."""

    error_code: str = "unauthorized"

    def __init__(self, message: str = "Missing or invalid API key.") -> None:
        super().__init__(message)


class RateLimitExceededError(DomainError):
    """Raised when a client exceeds its configured request quota."""

    error_code: str = "rate-limit-exceeded"

    def __init__(
        self,
        *,
        retry_after_seconds: int,
        message: str = "Rate limit exceeded. Please retry later.",
    ) -> None:
        self.retry_after_seconds = max(1, retry_after_seconds)
        super().__init__(message)
