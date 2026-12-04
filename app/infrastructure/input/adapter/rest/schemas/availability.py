"""Strict Pydantic v2 schemas and mappers for BIAN Branch Location Operations."""

from datetime import UTC, date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.domain.model.availability import BranchAvailability
from app.domain.type.availability_status import AvailabilityStatus, ProviderStatus, SlotStatus
from app.domain.type.service_type import ServiceType


class AvailabilitySlotResponse(BaseModel):
    """Normalized appointment slot DTO matching openapi/openapi.yaml AvailabilitySlot."""

    model_config = ConfigDict(extra="forbid")

    slot_id: str
    start_time: str = Field(pattern=r"^\d{2}:\d{2}(:\d{2})?$")
    end_time: str = Field(pattern=r"^\d{2}:\d{2}(:\d{2})?$")
    service_type: ServiceType
    status: SlotStatus
    provider_id: str
    available_spots: int = Field(ge=0)


class ProviderWarningResponse(BaseModel):
    """Structured partial-degradation warning DTO matching openapi/openapi.yaml."""

    model_config = ConfigDict(extra="forbid")

    provider_id: str
    status: ProviderStatus
    message: str


class BranchAvailabilityResponse(BaseModel):
    """Aggregated availability DTO matching openapi/openapi.yaml BranchAvailabilityResponse."""

    model_config = ConfigDict(extra="forbid")

    branch_id: str
    branch_name: str
    date: date
    service_type: ServiceType | None
    completeness_status: AvailabilityStatus
    slots: list[AvailabilitySlotResponse]
    warnings: list[ProviderWarningResponse]
    providers_queried: list[str]
    providers_succeeded: list[str]
    generated_at: datetime


def to_availability_response(availability: BranchAvailability) -> BranchAvailabilityResponse:
    """Map a pure domain BranchAvailability aggregate to its REST DTO."""
    generated_at = availability.generated_at or datetime.now(UTC)
    return BranchAvailabilityResponse(
        branch_id=availability.branch_id,
        branch_name=availability.branch_name,
        date=availability.target_date,
        service_type=availability.service_type,
        completeness_status=availability.completeness_status,
        slots=[
            AvailabilitySlotResponse(
                slot_id=slot.slot_id,
                start_time=slot.start_time.strftime("%H:%M"),
                end_time=slot.end_time.strftime("%H:%M"),
                service_type=slot.service_type,
                status=slot.status,
                provider_id=slot.provider_id,
                available_spots=slot.available_spots,
            )
            for slot in availability.slots
        ],
        warnings=[
            ProviderWarningResponse(
                provider_id=warning.provider_id,
                status=warning.status,
                message=warning.message,
            )
            for warning in availability.warnings
        ],
        providers_queried=list(availability.providers_queried),
        providers_succeeded=list(availability.providers_succeeded),
        generated_at=generated_at,
    )
