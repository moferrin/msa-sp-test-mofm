"""Outbound port for commercial branch catalog persistence."""

from typing import Protocol

from app.domain.model.branch import Branch
from app.domain.type.region import Region
from app.domain.type.service_type import ServiceType


class BranchRepositoryPort(Protocol):
    """Read-only repository port for Banco Pichincha commercial branches."""

    async def find_by_id(self, branch_id: str) -> Branch | None:
        """Return a branch by identifier (or None if unknown)."""
        ...

    async def find_all(
        self,
        *,
        city: str | None = None,
        province: str | None = None,
        region: Region | None = None,
        service_type: ServiceType | None = None,
    ) -> list[Branch]:
        """Return enabled branches matching all supplied filters."""
        ...
