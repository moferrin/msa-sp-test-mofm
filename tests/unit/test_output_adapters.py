"""Unit tests for output adapters: cache, circuit breaker, repository, providers, and logging."""

import asyncio
from datetime import date, time
from typing import Any

import httpx
import pytest

from app.domain.exception.errors import (
    ProviderCircuitOpenError,
    ProviderPayloadError,
    ProviderXmlSecurityError,
)
from app.domain.type.availability_status import CircuitState, ProviderStatus, SlotStatus
from app.domain.type.region import Region
from app.domain.type.service_type import ServiceType
from app.infrastructure.config.logging import (
    _inject_correlation_id,
    _scrub_secrets,
    configure_logging,
    register_secrets,
    reset_correlation_id,
    set_correlation_id,
)
from app.infrastructure.output.adapter.cache.memory_cache import MemoryCacheAdapter
from app.infrastructure.output.adapter.provider.circuit_breaker import CircuitBreaker
from app.infrastructure.output.adapter.provider.provider_a_adapter import ProviderAAdapter
from app.infrastructure.output.adapter.provider.provider_b_adapter import ProviderBAdapter
from app.infrastructure.output.adapter.provider.provider_c_adapter import ProviderCAdapter
from app.infrastructure.output.adapter.repository.in_memory_branch_repository import (
    InMemoryBranchRepository,
)


class FakeClock:
    """Deterministic monotonic clock for TTL and circuit breaker cooldown tests."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# ---------------------------------------------------------------------------
# 1. InMemoryBranchRepository
# ---------------------------------------------------------------------------


async def test_in_memory_branch_repository_filters_and_lookup() -> None:
    repo = InMemoryBranchRepository()

    assert await repo.find_by_id("   ") is None
    assert await repo.find_by_id("br-001") is not None
    disabled = await repo.find_by_id("BR-010")
    assert disabled is not None and disabled.enabled is False

    sierra_credits = await repo.find_all(region=Region.SIERRA, service_type=ServiceType.CREDITS)
    assert all(b.enabled and b.region is Region.SIERRA for b in sierra_credits)
    assert "BR-010" not in {b.branch_id for b in sierra_credits}

    guayas = await repo.find_all(province="  guayas ", city=" guayaquil ")
    assert [b.branch_id for b in guayas] == ["BR-002", "BR-008"]


# ---------------------------------------------------------------------------
# 2. MemoryCacheAdapter (TTL, Singleflight, Concurrency, LRU, Invalidation)
# ---------------------------------------------------------------------------


async def test_memory_cache_monotonic_ttl_expiry_and_invalidation() -> None:
    clock = FakeClock(1000.0)
    cache = MemoryCacheAdapter(max_entries=10, clock=clock)
    assert cache.backend == "memory"

    # Non-positive TTL is a no-op.
    await cache.set("zero", "value", ttl_seconds=0)
    assert await cache.get("zero") is None

    await cache.set("branches:list:quito", ["BR-001"], ttl_seconds=30)
    hit = await cache.get("branches:list:quito")
    assert hit == (["BR-001"], 30)

    clock.advance(29.2)
    hit_near_expiry = await cache.get("branches:list:quito")
    assert hit_near_expiry == (["BR-001"], 1)

    clock.advance(1.0)
    assert await cache.get("branches:list:quito") is None

    # delete, delete_by_prefix, clear
    await cache.set("avail:1", "a", ttl_seconds=60)
    await cache.set("avail:2", "b", ttl_seconds=60)
    await cache.set("branch:1", "c", ttl_seconds=60)
    assert await cache.delete("avail:1") is True
    assert await cache.delete("missing") is False
    assert await cache.delete_by_prefix("avail:") == 1
    assert await cache.clear() == 1
    assert cache.stats().entries == 0


async def test_memory_cache_singleflight_coalescing_and_concurrent_distinct_keys() -> None:
    cache = MemoryCacheAdapter()
    loader_calls = 0
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_loader() -> str:
        nonlocal loader_calls
        loader_calls += 1
        started.set()
        await release.wait()
        return "computed-value"

    tasks = [asyncio.create_task(cache.get_or_load("same-key", 45, slow_loader)) for _ in range(10)]
    await started.wait()
    await asyncio.sleep(0)
    release.set()

    results = await asyncio.gather(*tasks)
    assert loader_calls == 1
    assert all(val == "computed-value" for val, _, _ in results)
    assert sum(1 for _, hit, _ in results if hit) == 9
    assert sum(1 for _, hit, _ in results if not hit) == 1
    assert cache.stats().hits == 9
    assert cache.stats().misses == 1

    # Distinct keys MUST execute concurrently (would deadlock if a global lock were used).
    key_a_entered = asyncio.Event()
    key_b_entered = asyncio.Event()

    async def loader_a() -> str:
        key_a_entered.set()
        await asyncio.wait_for(key_b_entered.wait(), timeout=1.0)
        return "A"

    async def loader_b() -> str:
        key_b_entered.set()
        await asyncio.wait_for(key_a_entered.wait(), timeout=1.0)
        return "B"

    res_a, res_b = await asyncio.gather(
        cache.get_or_load("key-a", 45, loader_a),
        cache.get_or_load("key-b", 45, loader_b),
    )
    assert res_a == ("A", False, 45)
    assert res_b == ("B", False, 45)


async def test_memory_cache_lru_eviction_and_should_cache_false() -> None:
    cache = MemoryCacheAdapter(max_entries=2)
    await cache.set("k1", 1, ttl_seconds=60)
    await cache.set("k2", 2, ttl_seconds=60)
    # Touch k1 so k2 becomes least recently used.
    assert await cache.get("k1") is not None
    await cache.set("k3", 3, ttl_seconds=60)

    assert await cache.get("k2") is None
    assert await cache.get("k1") is not None
    assert await cache.get("k3") is not None
    assert cache.stats().evictions >= 1

    # should_cache=False returns uncached value with ttl=0.
    val, hit, ttl = await cache.get_or_load(
        "partial-key",
        45,
        lambda: asyncio.sleep(0, result="partial"),
        should_cache=lambda _: False,
    )
    assert (val, hit, ttl) == ("partial", False, 0)
    assert await cache.get("partial-key") is None


# ---------------------------------------------------------------------------
# 3. CircuitBreaker State Machine
# ---------------------------------------------------------------------------


async def test_circuit_breaker_full_lifecycle_and_half_open_reopen() -> None:
    clock = FakeClock(500.0)
    cb = CircuitBreaker(
        provider_id="provider-c",
        failure_threshold=3,
        recovery_timeout_seconds=30.0,
        clock=clock,
    )
    assert cb.provider_id == "provider-c"
    assert cb.state is CircuitState.CLOSED

    # 3 consecutive failures open the circuit.
    for _ in range(3):
        await cb.before_call()
        await cb.record_failure()
    assert cb.state is CircuitState.OPEN
    assert cb.failure_count == 3

    # Calls during cooldown fail fast.
    with pytest.raises(ProviderCircuitOpenError):
        await cb.before_call()

    # Cooldown elapses -> transitions to HALF_OPEN.
    clock.advance(30.0)
    assert cb.state is CircuitState.HALF_OPEN

    # Single probe allowed; concurrent second probe rejected.
    await cb.before_call()
    with pytest.raises(ProviderCircuitOpenError):
        await cb.before_call()

    # Half-open probe fails -> re-opens circuit with fresh cooldown.
    await cb.record_failure()
    assert cb.state is CircuitState.OPEN
    with pytest.raises(ProviderCircuitOpenError):
        await cb.before_call()

    # After second cooldown, probe succeeds -> transitions to CLOSED.
    clock.advance(30.0)
    await cb.before_call()
    await cb.record_success()
    assert cb.state is CircuitState.CLOSED
    assert cb.failure_count == 0

    await cb.reset()
    assert cb.state is CircuitState.CLOSED


# ---------------------------------------------------------------------------
# 4. BaseHttpProvider & Provider A / B / C Adapters (ACL, Retries, XXE)
# ---------------------------------------------------------------------------


async def test_provider_a_retries_on_503_then_succeeds_and_propagates_correlation_id() -> None:
    attempts = 0
    seen_correlation_ids: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        seen_correlation_ids.append(request.headers.get("X-Correlation-ID"))
        if attempts < 3:
            return httpx.Response(503, json={"error": "transient"})
        return httpx.Response(
            200,
            json={
                "schedule": {
                    "services": [
                        {
                            "serviceCode": "CREDITS",
                            "windows": [
                                {
                                    "id": "PA-1",
                                    "from": "09:00",
                                    "to": "09:30",
                                    "state": "AVAILABLE",
                                    "capacity": 3,
                                }
                            ],
                        }
                    ]
                }
            },
        )

    token = set_correlation_id("corr-retry-test")
    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = ProviderAAdapter(
                base_url="http://provider-a.local",
                http_client=client,
                circuit_breaker=CircuitBreaker(provider_id="provider-a"),
                retry_max_attempts=3,
                retry_base_delay_seconds=0.0,
                retry_max_delay_seconds=0.0,
            )
            result = await adapter.fetch_availability(
                "BR-001", date(2026, 12, 10), ServiceType.CREDITS
            )
    finally:
        reset_correlation_id(token)

    assert attempts == 3
    assert seen_correlation_ids == ["corr-retry-test"] * 3
    assert result.status is ProviderStatus.OK
    assert len(result.slots) == 1
    assert result.slots[0].slot_id == "PA-1"
    assert result.slots[0].start_time == time(9, 0)
    assert result.slots[0].provider_id == "provider-a"


async def test_base_http_provider_never_retries_4xx_and_handles_timeout_transport_and_cb() -> None:
    attempts_400 = 0

    def handler_400(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts_400
        attempts_400 += 1
        return httpx.Response(400, json={"error": "bad_request"})

    cb = CircuitBreaker(provider_id="provider-a", failure_threshold=2)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_400)) as client:
        adapter = ProviderAAdapter(
            base_url="http://provider-a.local",
            http_client=client,
            circuit_breaker=cb,
            retry_max_attempts=3,
            retry_base_delay_seconds=0.0,
            retry_max_delay_seconds=0.0,
        )
        res_400 = await adapter.fetch_availability("BR-001", date(2026, 12, 10))

    assert attempts_400 == 1  # NEVER retried on 4xx.
    assert res_400.status is ProviderStatus.ERROR
    assert cb.failure_count == 0  # Client error does not trip CB.

    # Timeout retries and increments CB.
    timeout_attempts = 0

    def handler_timeout(request: httpx.Request) -> httpx.Response:
        nonlocal timeout_attempts
        timeout_attempts += 1
        raise httpx.ReadTimeout("read timed out", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_timeout)) as client:
        adapter_to = ProviderAAdapter(
            base_url="http://provider-a.local",
            http_client=client,
            circuit_breaker=cb,
            retry_max_attempts=3,
            retry_base_delay_seconds=0.0,
            retry_max_delay_seconds=0.0,
        )
        res_timeout = await adapter_to.fetch_availability("BR-001", date(2026, 12, 10))
        assert timeout_attempts == 3
        assert res_timeout.status is ProviderStatus.TIMEOUT
        assert cb.failure_count == 1

    # Transport error trips CB (threshold=2), next call fails fast with CIRCUIT_OPEN (0 calls).
    transport_attempts = 0

    def handler_transport(request: httpx.Request) -> httpx.Response:
        nonlocal transport_attempts
        transport_attempts += 1
        raise httpx.ConnectError("connection refused", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_transport)) as client:
        adapter_err = ProviderAAdapter(
            base_url="http://provider-a.local",
            http_client=client,
            circuit_breaker=cb,
            retry_max_attempts=2,
            retry_base_delay_seconds=0.0,
            retry_max_delay_seconds=0.0,
        )
        res_transport = await adapter_err.fetch_availability("BR-001", date(2026, 12, 10))
        assert res_transport.status is ProviderStatus.ERROR
        assert transport_attempts == 2
        assert adapter_err.circuit_state is CircuitState.OPEN

        res_open = await adapter_err.fetch_availability("BR-001", date(2026, 12, 10))
        assert res_open.status is ProviderStatus.CIRCUIT_OPEN
        assert transport_attempts == 2  # Zero network I/O when OPEN.
        assert await adapter_err.check_health() is False


async def test_provider_b_xml_acl_legacy_codes_and_defusedxml_xxe_protection() -> None:
    legacy_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <BranchAvailabilityResponse provider="provider-b" branchCode="BR-001" date="2026-12-10">
      <Slots>
        <Slot id="PB-1" serviceType="APERTURA_CTA" status="DISPONIBLE" availableSpots="3">
          <StartTime>09:30</StartTime>
          <EndTime>10:00</EndTime>
        </Slot>
        <Slot id="PB-2" serviceType="CRED_COM" status="LIMITADO" availableSpots="1">
          <StartTime>11:00</StartTime>
          <EndTime>11:30</EndTime>
        </Slot>
        <Slot id="PB-3" serviceType="INV_BANC" status="NO_DISPONIBLE" availableSpots="0">
          <StartTime>14:00</StartTime>
          <EndTime>14:30</EndTime>
        </Slot>
      </Slots>
    </BranchAvailabilityResponse>
    """

    xxe_payload = """<?xml version="1.0" encoding="UTF-8"?>
    <!DOCTYPE foo [
      <!ENTITY xxe SYSTEM "file:///etc/passwd">
    ]>
    <BranchAvailabilityResponse>
      <Slots>
        <Slot id="&xxe;" serviceType="CREDITS" status="AVAILABLE" availableSpots="1">
          <StartTime>09:00</StartTime>
          <EndTime>09:30</EndTime>
        </Slot>
      </Slots>
    </BranchAvailabilityResponse>
    """

    billion_laughs_payload = """<?xml version="1.0"?>
    <!DOCTYPE lolz [
      <!ENTITY lol "lol">
      <!ENTITY lol2 "&lol;&lol;&lol;&lol;">
    ]>
    <BranchAvailabilityResponse><Slots/></BranchAvailabilityResponse>
    """

    xxe_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal xxe_attempts
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        xxe_attempts += 1
        return httpx.Response(
            200, content=xxe_payload.encode(), headers={"content-type": "application/xml"}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = ProviderBAdapter(
            base_url="http://provider-b.local",
            http_client=client,
            circuit_breaker=CircuitBreaker(provider_id="provider-b"),
            retry_max_attempts=3,
            retry_base_delay_seconds=0.0,
            retry_max_delay_seconds=0.0,
        )

        # Legacy Spanish XML code translation.
        slots = adapter.parse_xml_slots(legacy_xml)
        assert len(slots) == 3
        assert slots[0].service_type is ServiceType.ACCOUNT_OPENING
        assert slots[0].status is SlotStatus.AVAILABLE
        assert slots[1].service_type is ServiceType.CREDITS
        assert slots[1].status is SlotStatus.LIMITED
        assert slots[2].service_type is ServiceType.INVESTMENTS
        assert slots[2].status is SlotStatus.UNAVAILABLE

        # Direct defusedxml XXE / DTD / entity / malformed XML rejection.
        with pytest.raises(ProviderXmlSecurityError):
            adapter.parse_xml_slots(xxe_payload)
        with pytest.raises(ProviderXmlSecurityError):
            adapter.parse_xml_slots(billion_laughs_payload)
        with pytest.raises(ProviderXmlSecurityError):
            adapter.parse_xml_slots("<BranchAvailabilityResponse><Slots>")

        # Malformed schema raises ProviderPayloadError.
        with pytest.raises(ProviderPayloadError):
            adapter.parse_xml_slots("<WrongRoot/>")
        with pytest.raises(ProviderPayloadError):
            adapter.parse_xml_slots("<BranchAvailabilityResponse/>")

        # End-to-end XXE HTTP response is rejected in 1 attempt (never retried!).
        res_xxe = await adapter.fetch_availability("BR-001", date(2026, 12, 10))
        assert xxe_attempts == 1
        assert res_xxe.status is ProviderStatus.ERROR
        assert "DTD" in (res_xxe.error_message or "")
        assert await adapter.check_health() is True


async def test_provider_a_and_c_payload_validation_errors() -> None:
    def invalid_json_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    async with httpx.AsyncClient(transport=httpx.MockTransport(invalid_json_handler)) as client:
        adapter_a = ProviderAAdapter(
            base_url="http://provider-a.local",
            http_client=client,
            circuit_breaker=CircuitBreaker(provider_id="provider-a"),
            retry_max_attempts=1,
        )
        adapter_c = ProviderCAdapter(
            base_url="http://provider-c.local",
            http_client=client,
            circuit_breaker=CircuitBreaker(provider_id="provider-c"),
            retry_max_attempts=1,
        )

        res_a = await adapter_a.fetch_availability("BR-001", date(2026, 12, 10))
        res_c = await adapter_c.fetch_availability("BR-001", date(2026, 12, 10))
        assert res_a.status is ProviderStatus.ERROR
        assert res_c.status is ProviderStatus.ERROR

        # Provider A ACL edge cases.
        with pytest.raises(ProviderPayloadError):
            adapter_a.parse_payload(["not-a-dict"])
        with pytest.raises(ProviderPayloadError):
            adapter_a.parse_payload(
                {"schedule": {"services": [{"serviceCode": "BAD", "windows": []}]}}
            )
        with pytest.raises(ProviderPayloadError):
            adapter_a.parse_payload(
                {
                    "schedule": {
                        "services": [
                            {
                                "serviceCode": "CREDITS",
                                "windows": [
                                    {
                                        "id": "PA-NEG",
                                        "from": "09:00",
                                        "to": "09:30",
                                        "state": "AVAILABLE",
                                        "capacity": -1,
                                    }
                                ],
                            }
                        ]
                    }
                }
            )

        # Provider C ACL valid & invalid cases.
        slots_c = adapter_c.parse_payload(
            {
                "items": [
                    {
                        "slot_ref": "PC-1",
                        "category": "INVESTMENTS",
                        "start": "12:00",
                        "end": "12:30",
                        "availability": "LIMITED",
                        "remaining": 1,
                    }
                ]
            }
        )
        assert len(slots_c) == 1
        assert slots_c[0].service_type is ServiceType.INVESTMENTS
        assert slots_c[0].status is SlotStatus.LIMITED

        with pytest.raises(ProviderPayloadError):
            adapter_c.parse_payload({"items": "not-a-list"})
        with pytest.raises(ProviderPayloadError):
            adapter_c.parse_payload(
                {
                    "items": [
                        {
                            "slot_ref": "PC-NEG",
                            "category": "CREDITS",
                            "start": "12:00",
                            "end": "12:30",
                            "availability": "AVAILABLE",
                            "remaining": -2,
                        }
                    ]
                }
            )


# ---------------------------------------------------------------------------
# 5. Secret-Safe Structured Logging Processors
# ---------------------------------------------------------------------------


def test_logging_processors_inject_correlation_id_and_scrub_secrets() -> None:
    configure_logging(log_level="INFO", secrets_to_scrub=("super-secret-api-key",))
    register_secrets(("super-secret-api-key",))
    token = set_correlation_id("corr-log-001")
    try:
        event: dict[str, Any] = {
            "event": "auth_attempt",
            "x-api-key": "super-secret-api-key",
            "detail": "Client sent super-secret-api-key in header",
            "nested": {
                "authorization": "Bearer abc",
                "items": ["safe", "leak=super-secret-api-key"],
                "pair": ("super-secret-api-key", 123),
            },
        }
        event = dict(_inject_correlation_id(None, "info", event))
        event = dict(_scrub_secrets(None, "info", event))
    finally:
        reset_correlation_id(token)

    assert event["correlation_id"] == "corr-log-001"
    assert event["x-api-key"] == "[REDACTED]"
    assert "super-secret-api-key" not in event["detail"]
    assert event["nested"]["authorization"] == "[REDACTED]"
    assert "super-secret-api-key" not in event["nested"]["items"][1]
    assert event["nested"]["pair"] == ("[REDACTED]", 123)
