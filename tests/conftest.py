"""Shared pytest fixtures and ASGI simulator routing transport."""

from collections.abc import AsyncIterator, Callable
from datetime import date, timedelta

import httpx
import pytest
from fastapi import FastAPI

from app.infrastructure.config.container import AppContainer, build_container
from app.infrastructure.config.settings import Settings
from app.main import create_app
from providers_sim.provider_a import create_app as create_provider_a_app
from providers_sim.provider_b import create_app as create_provider_b_app
from providers_sim.provider_c import create_app as create_provider_c_app

TEST_API_KEY = "test-pichincha-key-001"
TEST_SECONDARY_KEY = "test-pichincha-key-002"


class MultiAsgiTransport(httpx.AsyncBaseTransport):
    """Routes outbound httpx requests to local simulator ASGI apps by port."""

    def __init__(self, port_to_app: dict[int, FastAPI]) -> None:
        self._transports: dict[int, httpx.ASGITransport] = {
            port: httpx.ASGITransport(app=asgi_app) for port, asgi_app in port_to_app.items()
        }

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        port = request.url.port
        if port not in self._transports:
            raise httpx.ConnectError(
                f"No simulator registered for port {port}",
                request=request,
            )
        return await self._transports[port].handle_async_request(request)

    async def aclose(self) -> None:
        for transport in self._transports.values():
            await transport.aclose()


@pytest.fixture
def future_date() -> date:
    """Return a deterministic valid future date within the default 90-day horizon."""
    return date.today() + timedelta(days=5)


@pytest.fixture
def deterministic_simulators(monkeypatch: pytest.MonkeyPatch) -> dict[int, FastAPI]:
    """Configure local provider simulators with zero artificial delay and deterministic mode."""
    monkeypatch.setenv("PROVIDER_A_MIN_DELAY_MS", "0")
    monkeypatch.setenv("PROVIDER_A_MAX_DELAY_MS", "0")
    monkeypatch.setenv("PROVIDER_B_MIN_DELAY_MS", "0")
    monkeypatch.setenv("PROVIDER_B_MAX_DELAY_MS", "0")
    monkeypatch.setenv("PROVIDER_B_LEGACY_CODES", "false")
    monkeypatch.setenv("PROVIDER_C_MIN_DELAY_MS", "0")
    monkeypatch.setenv("PROVIDER_C_MAX_DELAY_MS", "0")
    monkeypatch.setenv("PROVIDER_C_MODE", "normal")
    monkeypatch.setenv("PROVIDER_C_FAIL_RATE", "0.0")

    return {
        8001: create_provider_a_app(),
        8002: create_provider_b_app(),
        8003: create_provider_c_app(),
    }


@pytest.fixture
def make_test_settings() -> Callable[..., Settings]:
    """Factory producing fast, isolated Settings instances for tests."""

    def _factory(**overrides: object) -> Settings:
        defaults: dict[str, object] = {
            "app_env": "test",
            "log_level": "WARNING",
            "api_keys": f"{TEST_API_KEY},{TEST_SECONDARY_KEY}",
            "rate_limit_requests_per_minute": 60,
            "rate_limit_window_seconds": 60,
            "cache_branch_ttl_seconds": 600,
            "cache_availability_ttl_seconds": 45,
            "cache_max_entries": 256,
            "max_booking_horizon_days": 90,
            "provider_a_base_url": "http://127.0.0.1:8001",
            "provider_b_base_url": "http://127.0.0.1:8002",
            "provider_c_base_url": "http://127.0.0.1:8003",
            "provider_connect_timeout_seconds": 1.0,
            "provider_read_timeout_seconds": 2.0,
            "provider_retry_max_attempts": 3,
            "provider_retry_base_delay_seconds": 0.0,
            "provider_retry_max_delay_seconds": 0.0,
            "provider_cb_failure_threshold": 3,
            "provider_cb_recovery_timeout_seconds": 30.0,
        }
        defaults.update(overrides)
        return Settings(**defaults)  # type: ignore[arg-type]

    return _factory


@pytest.fixture
async def simulator_http_client(
    deterministic_simulators: dict[int, FastAPI],
) -> AsyncIterator[httpx.AsyncClient]:
    """AsyncClient routing requests directly to the real simulator ASGI apps."""
    transport = MultiAsgiTransport(deterministic_simulators)
    async with httpx.AsyncClient(transport=transport) as client:
        yield client


@pytest.fixture
async def wired_app(
    make_test_settings: Callable[..., Settings],
    simulator_http_client: httpx.AsyncClient,
) -> AsyncIterator[tuple[FastAPI, AppContainer]]:
    """Build a FastAPI app wired to the real ASGI simulators via AppContainer."""
    settings = make_test_settings()
    container = build_container(settings, http_client=simulator_http_client)
    fastapi_app = create_app(settings, container=container)
    yield fastapi_app, container
