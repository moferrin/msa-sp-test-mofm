"""Commercial branch location domain model."""

from dataclasses import dataclass

from app.domain.type.region import Region
from app.domain.type.service_type import ServiceType


@dataclass(frozen=True, slots=True)
class Branch:
    """Represents a Banco Pichincha commercial branch location."""

    branch_id: str
    name: str
    city: str
    province: str
    region: Region
    address: str
    operating_hours: str
    service_types: tuple[ServiceType, ...]
    enabled: bool = True

    def supports_service(self, service_type: ServiceType) -> bool:
        """Return True if this branch offers the given commercial service type."""
        return service_type in self.service_types
