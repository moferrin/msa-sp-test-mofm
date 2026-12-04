"""Inbound port for branch servicing availability queries."""

from datetime import date
from typing import Protocol

from app.domain.model.availability import BranchAvailability
from app.domain.model.query_result import QueryResult
from app.domain.type.service_type import ServiceType


class GetBranchAvailabilityUseCase(Protocol):
    """Query commercial servicing availability for an enabled branch."""

    async def execute(
        self,
        branch_id: str,
        target_date: date,
        service_type: ServiceType | None = None,
    ) -> QueryResult[BranchAvailability]:
        """Return aggregated branch availability wrapped with cache metadata."""
        ...
