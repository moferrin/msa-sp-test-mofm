"""Strict Pydantic v2 REST schemas and domain-to-DTO mappers."""

from app.infrastructure.input.adapter.rest.schemas.availability import (
    AvailabilitySlotResponse,
    BranchAvailabilityResponse,
    ProviderWarningResponse,
    to_availability_response,
)
from app.infrastructure.input.adapter.rest.schemas.branch import (
    BranchListResponse,
    BranchResponse,
    to_branch_list_response,
    to_branch_response,
)
from app.infrastructure.input.adapter.rest.schemas.common import (
    CacheStatsResponse,
    LivenessResponse,
    ProviderHealthResponse,
    ReadinessResponse,
    to_cache_stats_response,
    to_readiness_response,
)

__all__ = [
    "AvailabilitySlotResponse",
    "BranchAvailabilityResponse",
    "BranchListResponse",
    "BranchResponse",
    "CacheStatsResponse",
    "LivenessResponse",
    "ProviderHealthResponse",
    "ProviderWarningResponse",
    "ReadinessResponse",
    "to_availability_response",
    "to_branch_list_response",
    "to_branch_response",
    "to_cache_stats_response",
    "to_readiness_response",
]
