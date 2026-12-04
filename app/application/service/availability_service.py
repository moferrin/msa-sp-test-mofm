"""Scatter-Gather availability aggregation service with COMPLETE-only Cache-Aside."""

import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta

from app.application.port.output.availability_provider import AvailabilityProviderPort
from app.application.port.output.branch_repository import BranchRepositoryPort
from app.application.port.output.cache_port import CachePort
from app.domain.exception.errors import (
    AllProvidersFailedError,
    BranchNotFoundError,
    InvalidQueryDateError,
    ProviderCircuitOpenError,
    ProviderTimeoutError,
)
from app.domain.model.availability import (
    AvailabilitySlot,
    BranchAvailability,
    ProviderResult,
    ProviderWarning,
)
from app.domain.model.branch import Branch
from app.domain.model.query_result import QueryResult
from app.domain.type.availability_status import AvailabilityStatus, ProviderStatus
from app.domain.type.service_type import ServiceType


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AvailabilityService:
    """Orchestrates branch validation, Cache-Aside singleflight, and Scatter-Gather."""

    def __init__(
        self,
        *,
        branch_repository: BranchRepositoryPort,
        providers: Sequence[AvailabilityProviderPort],
        cache: CachePort,
        cache_ttl_seconds: int = 45,
        max_booking_horizon_days: int = 90,
        today_provider: Callable[[], date] = date.today,
        now_provider: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._branch_repository = branch_repository
        self._providers = tuple(providers)
        self._cache = cache
        self._cache_ttl_seconds = cache_ttl_seconds
        self._max_booking_horizon_days = max_booking_horizon_days
        self._today_provider = today_provider
        self._now_provider = now_provider

    async def execute(
        self,
        branch_id: str,
        target_date: date,
        service_type: ServiceType | None = None,
    ) -> QueryResult[BranchAvailability]:
        """Query branch servicing availability with graceful degradation and caching."""
        self._validate_date_bounds(target_date)

        normalized_branch_id = branch_id.strip()
        branch = await self._branch_repository.find_by_id(normalized_branch_id)
        if branch is None or not branch.enabled:
            raise BranchNotFoundError(normalized_branch_id)

        cache_key = self._build_cache_key(branch.branch_id, target_date, service_type)

        async def _load() -> BranchAvailability:
            return await self._scatter_gather(branch, target_date, service_type)

        availability, cache_hit, effective_ttl = await self._cache.get_or_load(
            cache_key,
            self._cache_ttl_seconds,
            _load,
            should_cache=self._is_cacheable,
        )
        return QueryResult(
            data=availability,
            cache_hit=cache_hit,
            cache_ttl=effective_ttl,
            cache_key=cache_key,
        )

    def _validate_date_bounds(self, target_date: date) -> None:
        today = self._today_provider()
        max_date = today + timedelta(days=self._max_booking_horizon_days)
        if target_date < today or target_date > max_date:
            raise InvalidQueryDateError(
                target_date=target_date,
                min_date=today,
                max_date=max_date,
            )

    @staticmethod
    def _build_cache_key(
        branch_id: str,
        target_date: date,
        service_type: ServiceType | None,
    ) -> str:
        service_segment = service_type.value if service_type is not None else "ALL"
        return f"availability:{branch_id.upper()}:{target_date.isoformat()}:{service_segment}"

    @staticmethod
    def _is_cacheable(availability: BranchAvailability) -> bool:
        """Only COMPLETE responses are stored for the full healthy TTL."""
        return availability.completeness_status == AvailabilityStatus.COMPLETE

    async def _scatter_gather(
        self,
        branch: Branch,
        target_date: date,
        service_type: ServiceType | None,
    ) -> BranchAvailability:
        if service_type is not None and not branch.supports_service(service_type):
            return BranchAvailability(
                branch_id=branch.branch_id,
                branch_name=branch.name,
                target_date=target_date,
                service_type=service_type,
                completeness_status=AvailabilityStatus.COMPLETE,
                slots=(),
                warnings=(),
                providers_queried=(),
                providers_succeeded=(),
                generated_at=self._now_provider(),
            )

        if not self._providers:
            raise AllProvidersFailedError(
                branch_id=branch.branch_id,
                target_date=target_date,
                message="No availability providers are configured.",
            )

        results = await asyncio.gather(
            *(
                self._query_provider(provider, branch.branch_id, target_date, service_type)
                for provider in self._providers
            )
        )

        allowed_services = {service_type} if service_type is not None else set(branch.service_types)
        merged_slots: list[AvailabilitySlot] = []
        warnings: list[ProviderWarning] = []
        providers_queried: list[str] = []
        providers_succeeded: list[str] = []

        for result in results:
            providers_queried.append(result.provider_id)
            if result.is_success:
                providers_succeeded.append(result.provider_id)
                merged_slots.extend(
                    slot for slot in result.slots if slot.service_type in allowed_services
                )
            else:
                fallback_message = (
                    f"Provider '{result.provider_id}' returned status {result.status.value}."
                )
                warnings.append(
                    ProviderWarning(
                        provider_id=result.provider_id,
                        status=result.status,
                        message=result.error_message or fallback_message,
                    )
                )

        if not providers_succeeded:
            raise AllProvidersFailedError(
                branch_id=branch.branch_id,
                target_date=target_date,
                warnings=tuple(warnings),
            )

        merged_slots.sort(
            key=lambda slot: (
                slot.start_time,
                slot.end_time,
                slot.service_type.value,
                slot.provider_id,
                slot.slot_id,
            )
        )
        completeness = AvailabilityStatus.COMPLETE if not warnings else AvailabilityStatus.PARTIAL

        return BranchAvailability(
            branch_id=branch.branch_id,
            branch_name=branch.name,
            target_date=target_date,
            service_type=service_type,
            completeness_status=completeness,
            slots=tuple(merged_slots),
            warnings=tuple(warnings),
            providers_queried=tuple(providers_queried),
            providers_succeeded=tuple(providers_succeeded),
            generated_at=self._now_provider(),
        )

    @staticmethod
    async def _query_provider(
        provider: AvailabilityProviderPort,
        branch_id: str,
        target_date: date,
        service_type: ServiceType | None,
    ) -> ProviderResult:
        try:
            return await provider.fetch_availability(branch_id, target_date, service_type)
        except ProviderTimeoutError as exc:
            return ProviderResult(
                provider_id=provider.provider_id,
                status=ProviderStatus.TIMEOUT,
                error_message=exc.reason,
            )
        except ProviderCircuitOpenError as exc:
            return ProviderResult(
                provider_id=provider.provider_id,
                status=ProviderStatus.CIRCUIT_OPEN,
                error_message=exc.reason,
            )
        except Exception as exc:
            return ProviderResult(
                provider_id=provider.provider_id,
                status=ProviderStatus.ERROR,
                error_message=str(exc) or "Unexpected provider error.",
            )
