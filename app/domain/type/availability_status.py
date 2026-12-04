"""Availability completeness, slot, provider, and circuit breaker status types."""

from enum import StrEnum


class AvailabilityStatus(StrEnum):
    """Aggregation completeness level for a branch availability response."""

    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"


class SlotStatus(StrEnum):
    """Operational state of an individual servicing slot."""

    AVAILABLE = "AVAILABLE"
    LIMITED = "LIMITED"
    UNAVAILABLE = "UNAVAILABLE"


class ProviderStatus(StrEnum):
    """Execution outcome of a single external availability provider call."""

    OK = "OK"
    TIMEOUT = "TIMEOUT"
    ERROR = "ERROR"
    CIRCUIT_OPEN = "CIRCUIT_OPEN"


class CircuitState(StrEnum):
    """State machine states for a per-provider circuit breaker."""

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"
