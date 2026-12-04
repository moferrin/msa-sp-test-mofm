"""Strict Pydantic v2 schemas and mappers for BIAN Branch Location Management."""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from app.domain.model.branch import Branch
from app.domain.type.region import Region
from app.domain.type.service_type import ServiceType


class BranchResponse(BaseModel):
    """Commercial branch metadata DTO matching openapi/openapi.yaml Branch schema."""

    model_config = ConfigDict(extra="forbid")

    branch_id: str
    name: str
    city: str
    province: str
    region: Region
    address: str
    operating_hours: str
    service_types: list[ServiceType]
    enabled: bool


class BranchListResponse(BaseModel):
    """Branch directory collection DTO matching openapi/openapi.yaml BranchListResponse."""

    model_config = ConfigDict(extra="forbid")

    total: int = Field(ge=0)
    branches: list[BranchResponse]


def to_branch_response(branch: Branch) -> BranchResponse:
    """Map a pure domain Branch entity to its REST response DTO."""
    return BranchResponse(
        branch_id=branch.branch_id,
        name=branch.name,
        city=branch.city,
        province=branch.province,
        region=branch.region,
        address=branch.address,
        operating_hours=branch.operating_hours,
        service_types=list(branch.service_types),
        enabled=branch.enabled,
    )


def to_branch_list_response(branches: Sequence[Branch]) -> BranchListResponse:
    """Map a sequence of domain Branch entities to a BranchListResponse DTO."""
    items = [to_branch_response(branch) for branch in branches]
    return BranchListResponse(total=len(items), branches=items)
