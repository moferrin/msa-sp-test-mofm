"""Commercial servicing availability domain models."""

from dataclasses import dataclass
from datetime import date, datetime, time

from app.domain.type.availability_status import (
    AvailabilityStatus,
    ProviderStatus,
    SlotStatus,
)
from app.domain.type.service_type import ServiceType


@dataclass(frozen=True, slots=True)
class AvailabilitySlot:
    """Normalized commercial servicing appointment slot from a provider."""

    slot_id: str
    start_time: time
    end_time: time
    service_type: ServiceType
    status: SlotStatus
    provider_id: str
    available_spots: int = 1


@dataclass(frozen=True, slots=True)
class ProviderWarning:
    """Structured partial-degradation warning identifying a failed provider."""

    provider_id: str
    status: ProviderStatus
    message: str


@dataclass(frozen=True, slots=True)
class ProviderResult:
    """Normalized outcome of querying a single external availability provider."""

    provider_id: str
    status: ProviderStatus
    slots: tuple[AvailabilitySlot, ...] = ()
    error_message: str | None = None
    latency_ms: float = 0.0

    @property
    def is_success(self) -> bool:
        """Return True when the provider returned a valid availability response."""
        return self.status == ProviderStatus.OK


@dataclass(frozen=True, slots=True)
class BranchAvailability:
    """Aggregated availability snapshot for a branch on a target date."""

    branch_id: str
    branch_name: str
    target_date: date
    service_type: ServiceType | None
    completeness_status: AvailabilityStatus
    slots: tuple[AvailabilitySlot, ...]
    warnings: tuple[ProviderWarning, ...] = ()
    providers_queried: tuple[str, ...] = ()
    providers_succeeded: tuple[str, ...] = ()
    generated_at: datetime | None = None
