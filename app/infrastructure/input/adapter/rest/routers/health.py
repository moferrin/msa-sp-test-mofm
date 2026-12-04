"""Observability routers for unauthenticated health probes and authenticated cache telemetry."""

from fastapi import APIRouter, Depends, Response

from app.application.port.input.health_use_case import CacheStatsUseCase, HealthCheckUseCase
from app.infrastructure.input.adapter.rest.dependencies import (
    get_cache_stats_use_case,
    get_health_check_use_case,
)
from app.infrastructure.input.adapter.rest.schemas.common import (
    CacheStatsResponse,
    LivenessResponse,
    ReadinessResponse,
    to_cache_stats_response,
    to_readiness_response,
)
from app.infrastructure.input.adapter.rest.security import verify_api_key

router = APIRouter(tags=["Observability"])


@router.get(
    "/health/liveness",
    response_model=LivenessResponse,
    summary="Service liveness probe",
    operation_id="getLiveness",
)
async def get_liveness() -> LivenessResponse:
    """Return HTTP 200 when the service process is alive (no authentication required)."""
    return LivenessResponse(status="ok")


@router.get(
    "/health/readiness",
    response_model=ReadinessResponse,
    summary="Service readiness probe",
    operation_id="getReadiness",
)
async def get_readiness(
    response: Response,
    use_case: HealthCheckUseCase = Depends(get_health_check_use_case),
) -> ReadinessResponse:
    """Evaluate catalog, cache, and provider readiness (HTTP 200 ready/degraded, 503 unready)."""
    readiness = await use_case.check_readiness()
    response.status_code = 200 if readiness.ready else 503
    return to_readiness_response(readiness)


@router.get(
    "/api/v1/cache/stats",
    response_model=CacheStatsResponse,
    dependencies=[Depends(verify_api_key)],
    summary="Retrieve cache telemetry counters",
    operation_id="getCacheStats",
)
async def get_cache_stats(
    use_case: CacheStatsUseCase = Depends(get_cache_stats_use_case),
) -> CacheStatsResponse:
    """Return current in-memory Cache-Aside operational metrics."""
    return to_cache_stats_response(use_case.get_stats())
