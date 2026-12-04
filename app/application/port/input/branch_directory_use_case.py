"""Inbound ports for commercial branch directory queries and lookup."""

from typing import Protocol

from app.domain.model.branch import Branch
from app.domain.model.query_result import QueryResult
from app.domain.type.region import Region
from app.domain.type.service_type import ServiceType


class ListBranchesUseCase(Protocol):
    """List enabled commercial branches matching optional filters."""

    async def execute(
        self,
        *,
        city: str | None = None,
        province: str | None = None,
        region: Region | None = None,
        service_type: ServiceType | None = None,
    ) -> QueryResult[list[Branch]]:
        """Return matching enabled branches wrapped with cache metadata."""
        ...


class GetBranchUseCase(Protocol):
    """Retrieve a single enabled commercial branch by identifier."""

    async def get_by_id(self, branch_id: str) -> QueryResult[Branch]:
        """Return an enabled branch wrapped with cache metadata or raise BranchNotFoundError."""
        ...
