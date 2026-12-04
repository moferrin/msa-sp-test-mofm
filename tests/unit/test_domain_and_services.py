"""Unit tests for hexagonal architecture import purity, pure domain, and application services."""

import ast
import sys
from dataclasses import FrozenInstanceError
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pytest

from app.application.service.availability_service import AvailabilityService
from app.application.service.branch_directory_service import BranchDirectoryService
from app.application.service.observability_service import ObservabilityService
from app.domain.exception.errors import (
    AllProvidersFailedError,
    BranchNotFoundError,
    DomainError,
    InvalidFilterError,
    InvalidQueryDateError,
    ProviderCircuitOpenError,
    ProviderPayloadError,
    ProvidersUnavailableError,
    ProviderTimeoutError,
    ProviderXmlSecurityError,
    RateLimitExceededError,
    UnauthorizedError,
)
from app.domain.model.availability import (
    AvailabilitySlot,
    ProviderResult,
    ProviderWarning,
)
from app.domain.model.branch import Branch
from app.domain.model.cache import CacheStats
from app.domain.type.availability_status import (
    AvailabilityStatus,
    CircuitState,
    ProviderStatus,
    SlotStatus,
)
from app.domain.type.region import Region
from app.domain.type.service_type import ServiceType
from app.infrastructure.output.adapter.cache.memory_cache import MemoryCacheAdapter
from app.infrastructure.output.adapter.repository.in_memory_branch_repository import (
    InMemoryBranchRepository,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = PROJECT_ROOT / "app"


def _extract_imported_modules(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


# ---------------------------------------------------------------------------
# 1. Hexagonal Architecture AST Import Purity Guards
# ---------------------------------------------------------------------------


def test_domain_layer_uses_only_python_stdlib_and_domain_imports() -> None:
    """Every module under app/domain/ must stay 100% pure Python stdlib."""
    domain_files = sorted((APP_ROOT / "domain").rglob("*.py"))
    assert domain_files, "Expected domain Python files to exist."

    for py_file in domain_files:
        for module in _extract_imported_modules(py_file):
            root_pkg = module.split(".")[0]
            if module.startswith("app."):
                assert module.startswith("app.domain"), (
                    f"Domain file {py_file.relative_to(PROJECT_ROOT)} must not import {module}"
                )
            else:
                assert root_pkg in sys.stdlib_module_names, (
                    f"Domain file {py_file.relative_to(PROJECT_ROOT)} imports non-stdlib '{module}'"
                )


def test_application_layer_never_imports_infrastructure_or_frameworks() -> None:
    """Application ports and services must never depend on infrastructure or web frameworks."""
    forbidden_roots = {
        "fastapi",
        "starlette",
        "pydantic",
        "pydantic_settings",
        "httpx",
        "tenacity",
        "structlog",
        "defusedxml",
        "uvicorn",
    }
    app_files = sorted((APP_ROOT / "application").rglob("*.py"))
    assert app_files, "Expected application Python files to exist."

    for py_file in app_files:
        for module in _extract_imported_modules(py_file):
            assert not module.startswith("app.infrastructure"), (
                f"Application file {py_file.relative_to(PROJECT_ROOT)} imports infra '{module}'"
            )
            root_pkg = module.split(".")[0]
            assert root_pkg not in forbidden_roots, (
                f"Application file {py_file.relative_to(PROJECT_ROOT)} imports framework '{module}'"
            )


def test_routers_depend_only_on_inbound_ports_not_concrete_services_or_output_adapters() -> None:
    """REST routers must depend on inbound Protocol ports, never concrete services/output."""
    router_files = sorted((APP_ROOT / "infrastructure/input/adapter/rest/routers").rglob("*.py"))
    assert router_files, "Expected router Python files to exist."

    for py_file in router_files:
        for module in _extract_imported_modules(py_file):
            assert not module.startswith("app.application.service"), (
                f"Router {py_file.relative_to(PROJECT_ROOT)} must not import service '{module}'"
            )
            assert not module.startswith("app.infrastructure.output"), (
                f"Router {py_file.relative_to(PROJECT_ROOT)} must not import output '{module}'"
            )


# ---------------------------------------------------------------------------
# 2. Pure Domain Types, Models & Exceptions
# ---------------------------------------------------------------------------


def test_service_type_and_region_from_raw_normalization() -> None:
    assert ServiceType.from_raw("  credits ") is ServiceType.CREDITS
    assert ServiceType.from_raw("account_opening") is ServiceType.ACCOUNT_OPENING
    with pytest.raises(ValueError, match="Unsupported service_type"):
        ServiceType.from_raw("MORTGAGES")

    assert Region.from_raw("  sierra ") is Region.SIERRA
    assert Region.from_raw("galapagos") is Region.GALAPAGOS
    with pytest.raises(ValueError, match="Unsupported region"):
        Region.from_raw("ANTARCTICA")


def test_domain_models_immutability_and_helpers() -> None:
    branch = Branch(
        branch_id="BR-001",
        name="Agencia Matriz Amazonas",
        city="Quito",
        province="Pichincha",
        region=Region.SIERRA,
        address="Av. Amazonas",
        operating_hours="08:30-16:30",
        service_types=(ServiceType.ACCOUNT_OPENING, ServiceType.CREDITS),
    )
    assert branch.supports_service(ServiceType.CREDITS) is True
    assert branch.supports_service(ServiceType.INVESTMENTS) is False
    with pytest.raises(FrozenInstanceError):
        branch.name = "Changed"  # type: ignore[misc]

    ok_result = ProviderResult(provider_id="provider-a", status=ProviderStatus.OK)
    err_result = ProviderResult(provider_id="provider-c", status=ProviderStatus.TIMEOUT)
    assert ok_result.is_success is True
    assert err_result.is_success is False

    empty_stats = CacheStats(hits=0, misses=0, evictions=0, entries=0)
    assert empty_stats.hit_rate == 0.0
    populated_stats = CacheStats(hits=3, misses=1, evictions=0, entries=2)
    assert populated_stats.hit_rate == 0.75


def test_domain_exceptions_attributes_and_defaults() -> None:
    base = DomainError("boom", error_code="custom-error")
    assert base.error_code == "custom-error"
    assert base.message == "boom"

    not_found = BranchNotFoundError("BR-999")
    assert not_found.branch_id == "BR-999"
    assert not_found.error_code == "branch-not-found"

    date_err = InvalidQueryDateError(
        target_date=date(2026, 1, 1),
        min_date=date(2026, 12, 4),
        max_date=date(2027, 3, 4),
    )
    assert date_err.error_code == "validation-error"
    assert "2026-01-01" in date_err.message

    filter_err = InvalidFilterError(field="city", value="???")
    assert filter_err.field == "city"
    assert filter_err.error_code == "validation-error"

    warning = ProviderWarning(
        provider_id="provider-a",
        status=ProviderStatus.ERROR,
        message="Down",
    )
    all_failed = AllProvidersFailedError(
        branch_id="BR-001",
        target_date=date(2026, 12, 10),
        warnings=(warning,),
    )
    assert ProvidersUnavailableError is AllProvidersFailedError
    assert all_failed.error_code == "service-unavailable"
    assert all_failed.warnings == (warning,)

    timeout_err = ProviderTimeoutError(provider_id="provider-c")
    assert timeout_err.retryable is True
    assert ProviderCircuitOpenError(provider_id="provider-c").retryable is False
    assert ProviderXmlSecurityError(provider_id="provider-b").retryable is False
    assert ProviderPayloadError(provider_id="provider-a").retryable is False
    assert UnauthorizedError().error_code == "unauthorized"
    assert RateLimitExceededError(retry_after_seconds=0).retry_after_seconds == 1


# ---------------------------------------------------------------------------
# Fakes for Application Service Unit Tests
# ---------------------------------------------------------------------------


class FakeProvider:
    """In-memory AvailabilityProviderPort fake for deterministic service tests."""

    def __init__(
        self,
        provider_id: str,
        *,
        result: ProviderResult | None = None,
        exc: Exception | None = None,
        healthy: bool = True,
        health_exc: Exception | None = None,
        circuit_state: CircuitState = CircuitState.CLOSED,
    ) -> None:
        self._provider_id = provider_id
        self.result = result
        self.exc = exc
        self.healthy = healthy
        self.health_exc = health_exc
        self._circuit_state = circuit_state
        self.calls = 0
        self.health_calls = 0

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def circuit_state(self) -> CircuitState:
        return self._circuit_state

    async def fetch_availability(
        self,
        branch_id: str,
        target_date: date,
        service_type: ServiceType | None = None,
    ) -> ProviderResult:
        self.calls += 1
        if self.exc is not None:
            raise self.exc
        assert self.result is not None
        return self.result

    async def check_health(self) -> bool:
        self.health_calls += 1
        if self.health_exc is not None:
            raise self.health_exc
        return self.healthy


def _make_slot(
    slot_id: str,
    start: time,
    end: time,
    service: ServiceType,
    provider_id: str,
    status: SlotStatus = SlotStatus.AVAILABLE,
) -> AvailabilitySlot:
    return AvailabilitySlot(
        slot_id=slot_id,
        start_time=start,
        end_time=end,
        service_type=service,
        status=status,
        provider_id=provider_id,
        available_spots=2,
    )


# ---------------------------------------------------------------------------
# 3. AvailabilityService Unit Tests
# ---------------------------------------------------------------------------


async def test_availability_service_complete_sorted_and_cached_45s() -> None:
    today = date(2026, 12, 4)
    target = today + timedelta(days=3)
    repo = InMemoryBranchRepository()
    cache = MemoryCacheAdapter()

    provider_a = FakeProvider(
        "provider-a",
        result=ProviderResult(
            provider_id="provider-a",
            status=ProviderStatus.OK,
            slots=(
                _make_slot("PA-1100", time(11, 0), time(11, 30), ServiceType.CREDITS, "provider-a"),
            ),
        ),
    )
    provider_b = FakeProvider(
        "provider-b",
        result=ProviderResult(
            provider_id="provider-b",
            status=ProviderStatus.OK,
            slots=(
                _make_slot("PB-0900", time(9, 0), time(9, 30), ServiceType.CREDITS, "provider-b"),
            ),
        ),
    )
    provider_c = FakeProvider(
        "provider-c",
        result=ProviderResult(
            provider_id="provider-c",
            status=ProviderStatus.OK,
            slots=(
                _make_slot("PC-1000", time(10, 0), time(10, 30), ServiceType.CREDITS, "provider-c"),
            ),
        ),
    )

    service = AvailabilityService(
        branch_repository=repo,
        providers=(provider_a, provider_b, provider_c),
        cache=cache,
        cache_ttl_seconds=45,
        today_provider=lambda: today,
        now_provider=lambda: datetime(2026, 12, 4, 12, 0, tzinfo=UTC),
    )

    first = await service.execute("BR-001", target, ServiceType.CREDITS)
    assert first.cache_hit is False
    assert first.cache_ttl == 45
    assert first.data.completeness_status is AvailabilityStatus.COMPLETE
    assert first.data.warnings == ()
    assert [s.slot_id for s in first.data.slots] == ["PB-0900", "PC-1000", "PA-1100"]
    assert first.data.providers_queried == ("provider-a", "provider-b", "provider-c")
    assert first.data.providers_succeeded == ("provider-a", "provider-b", "provider-c")
    assert provider_a.calls == 1 and provider_b.calls == 1 and provider_c.calls == 1

    # Second identical call hits 45s cache with zero provider invocations.
    second = await service.execute("BR-001", target, ServiceType.CREDITS)
    assert second.cache_hit is True
    assert 1 <= second.cache_ttl <= 45
    assert second.data == first.data
    assert provider_a.calls == 1 and provider_b.calls == 1 and provider_c.calls == 1


async def test_availability_service_partial_degradation_is_not_cached() -> None:
    today = date(2026, 12, 4)
    target = today + timedelta(days=2)
    repo = InMemoryBranchRepository()
    cache = MemoryCacheAdapter()

    provider_a = FakeProvider(
        "provider-a",
        result=ProviderResult(
            provider_id="provider-a",
            status=ProviderStatus.OK,
            slots=(
                _make_slot(
                    "PA-0900", time(9, 0), time(9, 30), ServiceType.ACCOUNT_OPENING, "provider-a"
                ),
            ),
        ),
    )
    provider_b = FakeProvider(
        "provider-b",
        exc=ProviderTimeoutError(provider_id="provider-b", reason="Timed out after 2.0s"),
    )
    provider_c = FakeProvider(
        "provider-c",
        exc=ProviderCircuitOpenError(provider_id="provider-c", reason="Circuit OPEN"),
    )

    service = AvailabilityService(
        branch_repository=repo,
        providers=(provider_a, provider_b, provider_c),
        cache=cache,
        cache_ttl_seconds=45,
        today_provider=lambda: today,
    )

    partial = await service.execute("BR-001", target, ServiceType.ACCOUNT_OPENING)
    assert partial.cache_hit is False
    assert partial.cache_ttl == 0
    assert partial.data.completeness_status is AvailabilityStatus.PARTIAL
    assert [s.slot_id for s in partial.data.slots] == ["PA-0900"]
    assert {w.provider_id: w.status for w in partial.data.warnings} == {
        "provider-b": ProviderStatus.TIMEOUT,
        "provider-c": ProviderStatus.CIRCUIT_OPEN,
    }
    assert cache.stats().entries == 0

    # Providers recover: next query is NOT pinned to cached PARTIAL result.
    provider_b.exc = None
    provider_b.result = ProviderResult(provider_id="provider-b", status=ProviderStatus.OK)
    provider_c.exc = None
    provider_c.result = ProviderResult(provider_id="provider-c", status=ProviderStatus.OK)

    recovered = await service.execute("BR-001", target, ServiceType.ACCOUNT_OPENING)
    assert recovered.cache_hit is False
    assert recovered.cache_ttl == 45
    assert recovered.data.completeness_status is AvailabilityStatus.COMPLETE
    assert recovered.data.warnings == ()


async def test_availability_service_all_providers_failed_raises_503_error() -> None:
    today = date(2026, 12, 4)
    target = today + timedelta(days=1)
    repo = InMemoryBranchRepository()
    cache = MemoryCacheAdapter()

    providers = (
        FakeProvider("provider-a", exc=RuntimeError("socket reset")),
        FakeProvider(
            "provider-b",
            result=ProviderResult(provider_id="provider-b", status=ProviderStatus.ERROR),
        ),
        FakeProvider("provider-c", exc=ProviderCircuitOpenError(provider_id="provider-c")),
    )
    service = AvailabilityService(
        branch_repository=repo,
        providers=providers,
        cache=cache,
        today_provider=lambda: today,
    )

    with pytest.raises(AllProvidersFailedError) as exc_info:
        await service.execute("BR-001", target, ServiceType.CREDITS)

    assert len(exc_info.value.warnings) == 3
    assert {w.provider_id for w in exc_info.value.warnings} == {
        "provider-a",
        "provider-b",
        "provider-c",
    }

    # Zero configured providers also raises AllProvidersFailedError.
    empty_service = AvailabilityService(
        branch_repository=repo,
        providers=(),
        cache=cache,
        today_provider=lambda: today,
    )
    with pytest.raises(AllProvidersFailedError):
        await empty_service.execute("BR-001", target, ServiceType.CREDITS)


async def test_availability_service_date_bounds_and_branch_guards() -> None:
    today = date(2026, 12, 4)
    repo = InMemoryBranchRepository()
    cache = MemoryCacheAdapter()
    provider = FakeProvider(
        "provider-a",
        result=ProviderResult(provider_id="provider-a", status=ProviderStatus.OK),
    )
    service = AvailabilityService(
        branch_repository=repo,
        providers=(provider,),
        cache=cache,
        max_booking_horizon_days=90,
        today_provider=lambda: today,
    )

    # Past date rejected before provider fan-out.
    with pytest.raises(InvalidQueryDateError):
        await service.execute("BR-001", today - timedelta(days=1), ServiceType.CREDITS)
    assert provider.calls == 0

    # Date beyond 90-day horizon rejected.
    with pytest.raises(InvalidQueryDateError):
        await service.execute("BR-001", today + timedelta(days=91), ServiceType.CREDITS)
    assert provider.calls == 0

    # Exact boundaries succeed.
    res_today = await service.execute("BR-001", today, ServiceType.CREDITS)
    res_horizon = await service.execute("BR-001", today + timedelta(days=90), ServiceType.CREDITS)
    assert res_today.data.completeness_status is AvailabilityStatus.COMPLETE
    assert res_horizon.data.completeness_status is AvailabilityStatus.COMPLETE
    assert provider.calls == 2

    # Unknown and disabled branches raise BranchNotFoundError before fan-out.
    with pytest.raises(BranchNotFoundError):
        await service.execute("BR-999", today, ServiceType.CREDITS)
    with pytest.raises(BranchNotFoundError):
        await service.execute("BR-010", today, ServiceType.CREDITS)
    assert provider.calls == 2


async def test_availability_service_optional_service_type_and_unsupported_branch_service() -> None:
    today = date(2026, 12, 4)
    repo = InMemoryBranchRepository()
    cache = MemoryCacheAdapter()

    # BR-007 (Puerto Ayora) only supports ACCOUNT_OPENING.
    provider = FakeProvider(
        "provider-a",
        result=ProviderResult(
            provider_id="provider-a",
            status=ProviderStatus.OK,
            slots=(
                _make_slot(
                    "PA-ACC", time(9, 0), time(9, 30), ServiceType.ACCOUNT_OPENING, "provider-a"
                ),
                _make_slot(
                    "PA-INV", time(10, 0), time(10, 30), ServiceType.INVESTMENTS, "provider-a"
                ),
            ),
        ),
    )
    service = AvailabilityService(
        branch_repository=repo,
        providers=(provider,),
        cache=cache,
        today_provider=lambda: today,
    )

    # Requesting unsupported service_type short-circuits without provider fan-out.
    unsupported = await service.execute("BR-007", today, ServiceType.INVESTMENTS)
    assert unsupported.data.slots == ()
    assert unsupported.data.completeness_status is AvailabilityStatus.COMPLETE
    assert provider.calls == 0

    # Omitting service_type returns only slots for services enabled on BR-007.
    all_enabled = await service.execute("BR-007", today, None)
    assert [s.slot_id for s in all_enabled.data.slots] == ["PA-ACC"]
    assert provider.calls == 1


# ---------------------------------------------------------------------------
# 4. BranchDirectoryService Unit Tests
# ---------------------------------------------------------------------------


async def test_branch_directory_filters_normalization_disabled_exclusion_and_600s_cache() -> None:
    repo = InMemoryBranchRepository()
    cache = MemoryCacheAdapter()
    service = BranchDirectoryService(branch_repository=repo, cache=cache, cache_ttl_seconds=600)

    # Unfiltered returns all 9 enabled branches (excludes disabled BR-010).
    all_result = await service.execute()
    assert all_result.cache_hit is False
    assert all_result.cache_ttl == 600
    branch_ids = [b.branch_id for b in all_result.data]
    assert len(branch_ids) == 9
    assert "BR-010" not in branch_ids

    # Normalized whitespace/case filters share the same cache key.
    q1 = await service.execute(
        city="  quito  ",
        province="  PICHINCHA ",
        region=Region.SIERRA,
        service_type=ServiceType.CREDITS,
    )
    assert q1.cache_hit is False
    assert q1.cache_ttl == 600
    assert [b.branch_id for b in q1.data] == ["BR-001"]

    q2 = await service.execute(
        city="Quito",
        province="pichincha",
        region=Region.SIERRA,
        service_type=ServiceType.CREDITS,
    )
    assert q2.cache_hit is True
    assert q2.cache_key == q1.cache_key

    # Blank city string normalizes to None.
    blank_filter = await service.execute(city="   ")
    assert blank_filter.cache_hit is True
    assert len(blank_filter.data) == 9

    # Single branch lookup: MISS -> HIT and 404 on unknown/disabled.
    detail_miss = await service.get_by_id(" br-001 ")
    assert detail_miss.cache_hit is False
    assert detail_miss.cache_ttl == 600
    assert detail_miss.data.branch_id == "BR-001"

    detail_hit = await service.get_by_id("BR-001")
    assert detail_hit.cache_hit is True

    with pytest.raises(BranchNotFoundError):
        await service.get_by_id("BR-010")
    with pytest.raises(BranchNotFoundError):
        await service.get_by_id("BR-UNKNOWN")


# ---------------------------------------------------------------------------
# 5. ObservabilityService Unit Tests
# ---------------------------------------------------------------------------


async def test_observability_service_readiness_states_and_cache_stats() -> None:
    repo = InMemoryBranchRepository()
    cache = MemoryCacheAdapter()
    await cache.set("k1", "v1", ttl_seconds=60)
    await cache.get("k1")

    # All healthy -> ready.
    p_a = FakeProvider("provider-a", healthy=True)
    p_b = FakeProvider("provider-b", healthy=True)
    obs_ready = ObservabilityService(branch_repository=repo, providers=(p_a, p_b), cache=cache)
    status_ready = await obs_ready.check_readiness()
    assert status_ready.ready is True
    assert status_ready.status == "ready"
    assert status_ready.catalog_ready is True
    assert status_ready.cache_ready is True
    assert obs_ready.get_stats().hits == 1

    # One provider degraded/open circuit -> degraded (still ready).
    p_open = FakeProvider("provider-c", healthy=False, circuit_state=CircuitState.OPEN)
    p_err = FakeProvider("provider-d", health_exc=RuntimeError("probe failed"))
    obs_degraded = ObservabilityService(
        branch_repository=repo, providers=(p_a, p_open, p_err), cache=cache
    )
    status_degraded = await obs_degraded.check_readiness()
    assert status_degraded.ready is True
    assert status_degraded.status == "degraded"
    assert p_open.health_calls == 0  # OPEN circuit skipped network probe.

    # All circuits OPEN -> unready (503).
    p_open_1 = FakeProvider("provider-a", healthy=False, circuit_state=CircuitState.OPEN)
    p_open_2 = FakeProvider("provider-b", healthy=False, circuit_state=CircuitState.OPEN)
    obs_unready = ObservabilityService(
        branch_repository=repo, providers=(p_open_1, p_open_2), cache=cache
    )
    status_unready = await obs_unready.check_readiness()
    assert status_unready.ready is False
    assert status_unready.status == "unready"

    # Empty catalog -> unready.
    empty_repo = InMemoryBranchRepository(branches=())
    obs_no_catalog = ObservabilityService(
        branch_repository=empty_repo, providers=(p_a,), cache=cache
    )
    status_no_catalog = await obs_no_catalog.check_readiness()
    assert status_no_catalog.ready is False
    assert status_no_catalog.catalog_ready is False
