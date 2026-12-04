"""Immutable domain entity models."""

from app.domain.model.availability import (
    AvailabilitySlot,
    BranchAvailability,
    ProviderResult,
    ProviderWarning,
)
from app.domain.model.branch import Branch
from app.domain.model.cache import CacheStats
from app.domain.model.query_result import ProviderHealth, QueryResult, ReadinessStatus

__all__ = [
    "AvailabilitySlot",
    "Branch",
    "BranchAvailability",
    "CacheStats",
    "ProviderHealth",
    "ProviderResult",
    "ProviderWarning",
    "QueryResult",
    "ReadinessStatus",
]
