"""BIAN-aligned routers for Branch Location Management and Branch Location Operations."""

import re
from datetime import date

from fastapi import APIRouter, Depends, Path, Query, Response

from app.application.port.input.availability_use_case import GetBranchAvailabilityUseCase
from app.application.port.input.branch_directory_use_case import (
    GetBranchUseCase,
    ListBranchesUseCase,
)
from app.domain.exception.errors import InvalidFilterError
from app.domain.type.region import Region
from app.domain.type.service_type import ServiceType
from app.infrastructure.input.adapter.rest.dependencies import (
    get_availability_use_case,
    get_branch_use_case,
    get_cache_backend_name,
    get_list_branches_use_case,
)
from app.infrastructure.input.adapter.rest.schemas.availability import (
    BranchAvailabilityResponse,
    to_availability_response,
)
from app.infrastructure.input.adapter.rest.schemas.branch import (
    BranchListResponse,
    BranchResponse,
    to_branch_list_response,
    to_branch_response,
)
from app.infrastructure.input.adapter.rest.security import verify_api_key

router = APIRouter(
    prefix="/api/v1/branches",
    dependencies=[Depends(verify_api_key)],
)

_GEO_FILTER_PATTERN = re.compile(r"^[A-Za-zÀ-ÿ0-9 .\-]+$")
_BRANCH_ID_PATTERN = r"^[A-Za-z0-9\-_]+$"


def _validate_geo_filter(field: str, raw_value: str | None) -> str | None:
    if raw_value is None:
        return None
    cleaned = raw_value.strip()
    if not cleaned or len(cleaned) > 80 or not _GEO_FILTER_PATTERN.fullmatch(cleaned):
        raise InvalidFilterError(
            field=field,
            value=raw_value,
            message=f"Invalid characters or blank value for filter '{field}'.",
        )
    return cleaned


def _parse_region(raw_value: str | None) -> Region | None:
    if raw_value is None:
        return None
    try:
        return Region.from_raw(raw_value)
    except ValueError as exc:
        raise InvalidFilterError(field="region", value=raw_value, message=str(exc)) from exc


def _parse_service_type(raw_value: str | None) -> ServiceType | None:
    if raw_value is None:
        return None
    try:
        return ServiceType.from_raw(raw_value)
    except ValueError as exc:
        raise InvalidFilterError(field="service_type", value=raw_value, message=str(exc)) from exc


def _set_cache_headers(
    response: Response,
    *,
    cache_hit: bool,
    cache_ttl: int,
    cache_backend: str,
) -> None:
    response.headers["X-Cache"] = "HIT" if cache_hit else "MISS"
    response.headers["X-Cache-TTL"] = str(cache_ttl)
    response.headers["X-Cache-Backend"] = cache_backend


@router.get(
    "",
    response_model=BranchListResponse,
    tags=["Branch Location Management"],
    summary="List enabled commercial branches",
    operation_id="listBranches",
)
async def list_branches(
    response: Response,
    city: str | None = Query(default=None, min_length=1, max_length=80),
    province: str | None = Query(default=None, min_length=1, max_length=80),
    region: str | None = Query(default=None, min_length=1, max_length=32),
    service_type: str | None = Query(default=None, min_length=1, max_length=32),
    use_case: ListBranchesUseCase = Depends(get_list_branches_use_case),
    cache_backend: str = Depends(get_cache_backend_name),
) -> BranchListResponse:
    """List enabled commercial branches filtered by geography and service type."""
    clean_city = _validate_geo_filter("city", city)
    clean_province = _validate_geo_filter("province", province)
    parsed_region = _parse_region(region)
    parsed_service_type = _parse_service_type(service_type)

    result = await use_case.execute(
        city=clean_city,
        province=clean_province,
        region=parsed_region,
        service_type=parsed_service_type,
    )
    _set_cache_headers(
        response,
        cache_hit=result.cache_hit,
        cache_ttl=result.cache_ttl,
        cache_backend=cache_backend,
    )
    return to_branch_list_response(result.data)


@router.get(
    "/{branch_id}",
    response_model=BranchResponse,
    tags=["Branch Location Management"],
    summary="Retrieve enabled branch details",
    operation_id="getBranchById",
)
async def get_branch_by_id(
    response: Response,
    branch_id: str = Path(..., min_length=2, max_length=32, pattern=_BRANCH_ID_PATTERN),
    use_case: GetBranchUseCase = Depends(get_branch_use_case),
    cache_backend: str = Depends(get_cache_backend_name),
) -> BranchResponse:
    """Retrieve complete location metadata for a single enabled commercial branch."""
    result = await use_case.get_by_id(branch_id)
    _set_cache_headers(
        response,
        cache_hit=result.cache_hit,
        cache_ttl=result.cache_ttl,
        cache_backend=cache_backend,
    )
    return to_branch_response(result.data)


@router.get(
    "/{branch_id}/availability",
    response_model=BranchAvailabilityResponse,
    tags=["Branch Location Operations"],
    summary="Query commercial servicing availability for a branch",
    operation_id="getBranchAvailability",
)
async def get_branch_availability(
    response: Response,
    branch_id: str = Path(..., min_length=2, max_length=32, pattern=_BRANCH_ID_PATTERN),
    target_date: date = Query(..., alias="date"),
    service_type: str | None = Query(default=None, min_length=1, max_length=32),
    use_case: GetBranchAvailabilityUseCase = Depends(get_availability_use_case),
    cache_backend: str = Depends(get_cache_backend_name),
) -> BranchAvailabilityResponse:
    """Query aggregated commercial servicing availability across Providers A, B, and C."""
    parsed_service_type = _parse_service_type(service_type)
    result = await use_case.execute(
        branch_id=branch_id,
        target_date=target_date,
        service_type=parsed_service_type,
    )
    _set_cache_headers(
        response,
        cache_hit=result.cache_hit,
        cache_ttl=result.cache_ttl,
        cache_backend=cache_backend,
    )
    return to_availability_response(result.data)
