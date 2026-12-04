"""FastAPI dependency providers resolving inbound application use-case ports."""

from typing import cast

from fastapi import Request

from app.application.port.input.availability_use_case import GetBranchAvailabilityUseCase
from app.application.port.input.branch_directory_use_case import (
    GetBranchUseCase,
    ListBranchesUseCase,
)
from app.application.port.input.health_use_case import CacheStatsUseCase, HealthCheckUseCase


def get_list_branches_use_case(request: Request) -> ListBranchesUseCase:
    """Resolve the ListBranchesUseCase inbound port from application state."""
    return cast(ListBranchesUseCase, request.app.state.list_branches_use_case)


def get_branch_use_case(request: Request) -> GetBranchUseCase:
    """Resolve the GetBranchUseCase inbound port from application state."""
    return cast(GetBranchUseCase, request.app.state.get_branch_use_case)


def get_availability_use_case(request: Request) -> GetBranchAvailabilityUseCase:
    """Resolve the GetBranchAvailabilityUseCase inbound port from application state."""
    return cast(GetBranchAvailabilityUseCase, request.app.state.availability_use_case)


def get_health_check_use_case(request: Request) -> HealthCheckUseCase:
    """Resolve the HealthCheckUseCase inbound port from application state."""
    return cast(HealthCheckUseCase, request.app.state.health_check_use_case)


def get_cache_stats_use_case(request: Request) -> CacheStatsUseCase:
    """Resolve the CacheStatsUseCase inbound port from application state."""
    return cast(CacheStatsUseCase, request.app.state.cache_stats_use_case)


def get_cache_backend_name(request: Request) -> str:
    """Return the active cache backend label for diagnostic response headers."""
    return str(getattr(request.app.state, "cache_backend", "memory"))
