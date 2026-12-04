"""End-to-end ASGI tests for BIAN endpoints, auth, rate limit, cache, resilience, and OpenAPI."""

import uuid
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi import FastAPI
from pydantic import ValidationError

from app.infrastructure.config.container import AppContainer, build_container
from app.infrastructure.config.settings import Settings
from app.infrastructure.exception.problem_details import ProblemDetails
from app.infrastructure.input.adapter.rest.schemas.availability import BranchAvailabilityResponse
from app.infrastructure.input.adapter.rest.schemas.branch import BranchResponse
from app.infrastructure.input.adapter.rest.schemas.common import (
    CacheStatsResponse,
    LivenessResponse,
    ReadinessResponse,
)
from app.main import create_app
from providers_sim.provider_a import app as provider_a_app
from providers_sim.provider_b import app as provider_b_app
from providers_sim.provider_c import app as provider_c_app
from tests.conftest import TEST_API_KEY, TEST_SECONDARY_KEY

PROJECT_ROOT = Path(__file__).resolve().parents[2]
AUTH_HEADERS = {"X-API-Key": TEST_API_KEY}


def _assert_security_headers(response: httpx.Response) -> None:
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" in response.headers
    assert "Content-Security-Policy" in response.headers


def _assert_problem_details(
    response: httpx.Response,
    *,
    expected_status: int,
    expected_type_suffix: str,
    expected_cid: str | None = None,
) -> dict[str, Any]:
    assert response.status_code == expected_status
    assert response.headers["content-type"].startswith("application/problem+json")
    _assert_security_headers(response)
    body: dict[str, Any] = response.json()
    assert body["type"] == f"urn:pichincha:error:{expected_type_suffix}"
    assert body["status"] == expected_status
    assert body["title"]
    assert body["detail"]
    assert body["instance"]
    assert body["correlation_id"]
    if expected_cid is not None:
        assert body["correlation_id"] == expected_cid
        assert response.headers["X-Correlation-ID"] == expected_cid
    return body


# ---------------------------------------------------------------------------
# 1. Authentication, Correlation ID, Timing & Security Headers
# ---------------------------------------------------------------------------


async def test_auth_missing_and_invalid_api_key_return_401_without_secret_leakage(
    wired_app: tuple[FastAPI, AppContainer],
) -> None:
    fastapi_app, _ = wired_app
    transport = httpx.ASGITransport(app=fastapi_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Missing key -> 401 RFC 7807.
        resp_missing = await client.get(
            "/api/v1/branches",
            headers={"X-Correlation-ID": "corr-auth-missing"},
        )
        body_missing = _assert_problem_details(
            resp_missing,
            expected_status=401,
            expected_type_suffix="unauthorized",
            expected_cid="corr-auth-missing",
        )
        assert TEST_API_KEY not in resp_missing.text
        assert TEST_SECONDARY_KEY not in resp_missing.text
        assert body_missing["instance"] == "/api/v1/branches"

        # Invalid key -> 401 RFC 7807 without leaking configured keys.
        resp_invalid = await client.get(
            "/api/v1/branches",
            headers={"X-API-Key": "wrong-secret-key"},
        )
        _assert_problem_details(
            resp_invalid,
            expected_status=401,
            expected_type_suffix="unauthorized",
        )
        assert TEST_API_KEY not in resp_invalid.text
        assert TEST_SECONDARY_KEY not in resp_invalid.text
        assert "wrong-secret-key" not in resp_invalid.text
        # Auto-generated UUID correlation ID & response time header.
        uuid.UUID(resp_invalid.headers["X-Correlation-ID"])
        assert float(resp_invalid.headers["X-Response-Time-Ms"]) >= 0.0

        # Valid secondary key succeeds.
        resp_valid = await client.get(
            "/api/v1/branches",
            headers={"X-API-Key": TEST_SECONDARY_KEY, "X-Correlation-ID": "corr-auth-ok"},
        )
        assert resp_valid.status_code == 200
        _assert_security_headers(resp_valid)
        assert resp_valid.headers["X-Correlation-ID"] == "corr-auth-ok"
        assert float(resp_valid.headers["X-Response-Time-Ms"]) >= 0.0


# ---------------------------------------------------------------------------
# 2. Rate Limiting (429 + Retry-After, Health Probes Bypass)
# ---------------------------------------------------------------------------


async def test_rate_limit_enforced_with_retry_after_and_health_bypass(
    make_test_settings: Callable[..., Settings],
    simulator_http_client: httpx.AsyncClient,
) -> None:
    settings = make_test_settings(rate_limit_requests_per_minute=3, rate_limit_window_seconds=60)
    container = build_container(settings, http_client=simulator_http_client)
    fastapi_app = create_app(settings, container=container)

    transport = httpx.ASGITransport(app=fastapi_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        for _ in range(3):
            ok = await client.get("/api/v1/branches", headers=AUTH_HEADERS)
            assert ok.status_code == 200

        throttled = await client.get(
            "/api/v1/branches",
            headers={**AUTH_HEADERS, "X-Correlation-ID": "corr-rl-429"},
        )
        _assert_problem_details(
            throttled,
            expected_status=429,
            expected_type_suffix="rate-limit-exceeded",
            expected_cid="corr-rl-429",
        )
        assert int(throttled.headers["Retry-After"]) >= 1

        # Health probes bypass both API key auth and rate limiting.
        for _ in range(5):
            live = await client.get("/health/liveness")
            ready = await client.get("/health/readiness")
            assert live.status_code == 200
            assert ready.status_code == 200


# ---------------------------------------------------------------------------
# 3. Branch Directory Endpoints (BIAN Branch Location Management)
# ---------------------------------------------------------------------------


async def test_branch_directory_listing_filtering_detail_cache_and_404(
    wired_app: tuple[FastAPI, AppContainer],
) -> None:
    fastapi_app, _ = wired_app
    transport = httpx.ASGITransport(app=fastapi_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Unfiltered listing: MISS (TTL 600) -> HIT.
        resp1 = await client.get("/api/v1/branches", headers=AUTH_HEADERS)
        assert resp1.status_code == 200
        _assert_security_headers(resp1)
        assert resp1.headers["X-Cache"] == "MISS"
        assert resp1.headers["X-Cache-TTL"] == "600"
        assert resp1.headers["X-Cache-Backend"] == "memory"
        data1 = resp1.json()
        assert data1["total"] == 9
        assert "BR-010" not in {b["branch_id"] for b in data1["branches"]}

        resp2 = await client.get("/api/v1/branches", headers=AUTH_HEADERS)
        assert resp2.status_code == 200
        assert resp2.headers["X-Cache"] == "HIT"
        assert 1 <= int(resp2.headers["X-Cache-TTL"]) <= 600

        # Combined filters with whitespace & case normalization.
        filtered = await client.get(
            "/api/v1/branches",
            params={
                "city": "  quito ",
                "province": " PICHINCHA ",
                "region": "sierra",
                "service_type": "CREDITS",
            },
            headers=AUTH_HEADERS,
        )
        assert filtered.status_code == 200
        assert [b["branch_id"] for b in filtered.json()["branches"]] == ["BR-001"]

        # Valid filters matching zero enabled branches -> 200 empty list.
        empty = await client.get(
            "/api/v1/branches",
            params={"city": "Loja", "service_type": "INVESTMENTS"},
            headers=AUTH_HEADERS,
        )
        assert empty.status_code == 200
        assert empty.json() == {"total": 0, "branches": []}

        # Single branch detail lookup: MISS -> HIT.
        detail1 = await client.get("/api/v1/branches/BR-001", headers=AUTH_HEADERS)
        assert detail1.status_code == 200
        assert detail1.headers["X-Cache"] == "MISS"
        assert detail1.headers["X-Cache-TTL"] == "600"
        assert detail1.json()["branch_id"] == "BR-001"

        detail2 = await client.get("/api/v1/branches/BR-001", headers=AUTH_HEADERS)
        assert detail2.status_code == 200
        assert detail2.headers["X-Cache"] == "HIT"

        # Disabled branch BR-010 and unknown branch BR-999 -> 404 RFC 7807.
        disabled_resp = await client.get("/api/v1/branches/BR-010", headers=AUTH_HEADERS)
        _assert_problem_details(
            disabled_resp,
            expected_status=404,
            expected_type_suffix="branch-not-found",
        )
        unknown_resp = await client.get("/api/v1/branches/BR-999", headers=AUTH_HEADERS)
        _assert_problem_details(
            unknown_resp,
            expected_status=404,
            expected_type_suffix="branch-not-found",
        )


# ---------------------------------------------------------------------------
# 4. Branch Availability (Scatter-Gather COMPLETE, PARTIAL, 503, Cache)
# ---------------------------------------------------------------------------


async def test_availability_complete_cached_partial_degradation_and_recovery(
    wired_app: tuple[FastAPI, AppContainer],
    future_date: date,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fastapi_app, _ = wired_app
    transport = httpx.ASGITransport(app=fastapi_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1) All 3 real simulators healthy -> COMPLETE, MISS (45s) -> HIT.
        resp1 = await client.get(
            "/api/v1/branches/BR-001/availability",
            params={"date": future_date.isoformat(), "service_type": "CREDITS"},
            headers={**AUTH_HEADERS, "X-Correlation-ID": "corr-avail-complete"},
        )
        assert resp1.status_code == 200
        _assert_security_headers(resp1)
        assert resp1.headers["X-Cache"] == "MISS"
        assert resp1.headers["X-Cache-TTL"] == "45"
        assert resp1.headers["X-Correlation-ID"] == "corr-avail-complete"
        body1 = resp1.json()
        assert body1["completeness_status"] == "COMPLETE"
        assert body1["warnings"] == []
        assert set(body1["providers_queried"]) == {"provider-a", "provider-b", "provider-c"}
        assert set(body1["providers_succeeded"]) == {"provider-a", "provider-b", "provider-c"}
        # Slots chronologically sorted by start_time.
        start_times = [slot["start_time"] for slot in body1["slots"]]
        assert start_times == sorted(start_times)
        assert {slot["provider_id"] for slot in body1["slots"]} == {
            "provider-a",
            "provider-b",
            "provider-c",
        }

        resp2 = await client.get(
            "/api/v1/branches/BR-001/availability",
            params={"date": future_date.isoformat(), "service_type": "CREDITS"},
            headers=AUTH_HEADERS,
        )
        assert resp2.status_code == 200
        assert resp2.headers["X-Cache"] == "HIT"
        assert 1 <= int(resp2.headers["X-Cache-TTL"]) <= 45

        # 2) Optional service_type omitted aggregates all enabled services for BR-001.
        resp_all = await client.get(
            "/api/v1/branches/BR-001/availability",
            params={"date": future_date.isoformat()},
            headers=AUTH_HEADERS,
        )
        assert resp_all.status_code == 200
        assert resp_all.json()["service_type"] is None
        assert {s["service_type"] for s in resp_all.json()["slots"]} == {
            "ACCOUNT_OPENING",
            "CREDITS",
            "INVESTMENTS",
        }

        # 3) Provider C fails with 503 -> PARTIAL degradation, NOT cached (X-Cache-TTL: 0).
        monkeypatch.setenv("PROVIDER_C_MODE", "always_503")
        next_date = future_date + timedelta(days=1)
        resp_partial = await client.get(
            "/api/v1/branches/BR-001/availability",
            params={"date": next_date.isoformat(), "service_type": "ACCOUNT_OPENING"},
            headers=AUTH_HEADERS,
        )
        assert resp_partial.status_code == 200
        assert resp_partial.headers["X-Cache"] == "MISS"
        assert resp_partial.headers["X-Cache-TTL"] == "0"
        partial_body = resp_partial.json()
        assert partial_body["completeness_status"] == "PARTIAL"
        assert set(partial_body["providers_succeeded"]) == {"provider-a", "provider-b"}
        assert len(partial_body["warnings"]) == 1
        assert partial_body["warnings"][0]["provider_id"] == "provider-c"

        # 4) Provider C recovers immediately -> next call returns COMPLETE (not poisoned!).
        monkeypatch.setenv("PROVIDER_C_MODE", "normal")
        resp_recovered = await client.get(
            "/api/v1/branches/BR-001/availability",
            params={"date": next_date.isoformat(), "service_type": "ACCOUNT_OPENING"},
            headers=AUTH_HEADERS,
        )
        assert resp_recovered.status_code == 200
        assert resp_recovered.headers["X-Cache"] == "MISS"
        assert resp_recovered.headers["X-Cache-TTL"] == "45"
        assert resp_recovered.json()["completeness_status"] == "COMPLETE"
        assert resp_recovered.json()["warnings"] == []


async def test_availability_returns_503_when_all_providers_fail(
    make_test_settings: Callable[..., Settings],
    future_date: date,
) -> None:
    def always_503(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "down"})

    settings = make_test_settings()
    async with httpx.AsyncClient(transport=httpx.MockTransport(always_503)) as failing_client:
        container = build_container(settings, http_client=failing_client)
        fastapi_app = create_app(settings, container=container)
        transport = httpx.ASGITransport(app=fastapi_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get(
                "/api/v1/branches/BR-001/availability",
                params={"date": future_date.isoformat(), "service_type": "CREDITS"},
                headers={**AUTH_HEADERS, "X-Correlation-ID": "corr-all-503"},
            )
            _assert_problem_details(
                resp,
                expected_status=503,
                expected_type_suffix="service-unavailable",
                expected_cid="corr-all-503",
            )


# ---------------------------------------------------------------------------
# 5. Validation Errors (422 RFC 7807) & Strict Pydantic v2 extra="forbid"
# ---------------------------------------------------------------------------


async def test_validation_errors_422_and_strict_schema_extra_forbid(
    wired_app: tuple[FastAPI, AppContainer],
    future_date: date,
) -> None:
    fastapi_app, _ = wired_app
    transport = httpx.ASGITransport(app=fastapi_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Past date -> 422.
        past = date.today() - timedelta(days=2)
        resp_past = await client.get(
            "/api/v1/branches/BR-001/availability",
            params={"date": past.isoformat()},
            headers=AUTH_HEADERS,
        )
        body_past = _assert_problem_details(
            resp_past, expected_status=422, expected_type_suffix="validation-error"
        )
        assert body_past["errors"][0]["field"] == "date"

        # Malformed date -> 422.
        resp_bad_date = await client.get(
            "/api/v1/branches/BR-001/availability",
            params={"date": "2026-99-99"},
            headers=AUTH_HEADERS,
        )
        body_bad_date = _assert_problem_details(
            resp_bad_date, expected_status=422, expected_type_suffix="validation-error"
        )
        assert any(e["field"] == "date" for e in body_bad_date["errors"])

        # Invalid service_type -> 422.
        resp_bad_svc = await client.get(
            "/api/v1/branches/BR-001/availability",
            params={"date": future_date.isoformat(), "service_type": "MORTGAGES"},
            headers=AUTH_HEADERS,
        )
        body_bad_svc = _assert_problem_details(
            resp_bad_svc, expected_status=422, expected_type_suffix="validation-error"
        )
        assert body_bad_svc["errors"][0]["field"] == "service_type"

        # Invalid directory filters (region, city script injection, invalid branch_id pattern).
        resp_bad_region = await client.get(
            "/api/v1/branches", params={"region": "ANTARCTICA"}, headers=AUTH_HEADERS
        )
        _assert_problem_details(
            resp_bad_region, expected_status=422, expected_type_suffix="validation-error"
        )

        resp_bad_city = await client.get(
            "/api/v1/branches", params={"city": "Quito<script>"}, headers=AUTH_HEADERS
        )
        _assert_problem_details(
            resp_bad_city, expected_status=422, expected_type_suffix="validation-error"
        )

        resp_bad_branch_id = await client.get(
            "/api/v1/branches/BR$INVALID/availability",
            params={"date": future_date.isoformat()},
            headers=AUTH_HEADERS,
        )
        _assert_problem_details(
            resp_bad_branch_id, expected_status=422, expected_type_suffix="validation-error"
        )

    # Strict Pydantic v2 extra="forbid" rejects unknown fields on all REST schemas.
    with pytest.raises(ValidationError):
        LivenessResponse.model_validate({"status": "ok", "unexpected": True})
    with pytest.raises(ValidationError):
        CacheStatsResponse.model_validate(
            {"hits": 0, "misses": 0, "evictions": 0, "entries": 0, "hit_rate": 0.0, "extra": 1}
        )
    with pytest.raises(ValidationError):
        BranchResponse.model_validate(
            {
                "branch_id": "BR-001",
                "name": "Test",
                "city": "Quito",
                "province": "Pichincha",
                "region": "SIERRA",
                "address": "Av. Amazonas",
                "operating_hours": "08:30-16:30",
                "service_types": ["CREDITS"],
                "enabled": True,
                "unknown_field": "rejected",
            }
        )
    with pytest.raises(ValidationError):
        ProblemDetails.model_validate(
            {
                "type": "urn:pichincha:error:test",
                "title": "Test",
                "status": 400,
                "detail": "Test",
                "instance": "/test",
                "correlation_id": "cid-1",
                "extra_field": "nope",
            }
        )
    with pytest.raises(ValidationError):
        ReadinessResponse.model_validate(
            {
                "status": "ready",
                "ready": True,
                "catalog_ready": True,
                "cache_ready": True,
                "providers": [],
                "extra": 123,
            }
        )
    with pytest.raises(ValidationError):
        BranchAvailabilityResponse.model_validate(
            {
                "branch_id": "BR-001",
                "branch_name": "Test",
                "date": "2026-12-10",
                "service_type": None,
                "completeness_status": "COMPLETE",
                "slots": [],
                "warnings": [],
                "providers_queried": [],
                "providers_succeeded": [],
                "generated_at": "2026-12-04T12:00:00Z",
                "extra": "forbidden",
            }
        )


# ---------------------------------------------------------------------------
# 6. Health Probes, Cache Stats & Sanitized 500 Handler
# ---------------------------------------------------------------------------


async def test_health_probes_cache_stats_and_unhandled_500_sanitization(
    wired_app: tuple[FastAPI, AppContainer],
) -> None:
    fastapi_app, container = wired_app
    transport = httpx.ASGITransport(app=fastapi_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Liveness (public).
        live = await client.get("/health/liveness")
        assert live.status_code == 200
        assert live.json() == {"status": "ok"}
        _assert_security_headers(live)

        # Readiness (public, healthy).
        ready = await client.get("/health/readiness")
        assert ready.status_code == 200
        ready_body = ready.json()
        assert ready_body["status"] == "ready"
        assert ready_body["ready"] is True
        assert ready_body["catalog_ready"] is True
        assert ready_body["cache_ready"] is True
        assert len(ready_body["providers"]) == 3

        # Cache stats requires API key and reports live counters.
        stats_unauth = await client.get("/api/v1/cache/stats")
        assert stats_unauth.status_code == 401

        await client.get("/api/v1/branches", headers=AUTH_HEADERS)
        await client.get("/api/v1/branches", headers=AUTH_HEADERS)
        stats_resp = await client.get("/api/v1/cache/stats", headers=AUTH_HEADERS)
        assert stats_resp.status_code == 200
        stats_body = stats_resp.json()
        assert stats_body["misses"] >= 1
        assert stats_body["hits"] >= 1
        assert stats_body["entries"] >= 1
        assert 0.0 <= stats_body["hit_rate"] <= 1.0

        # Open all provider circuits -> readiness returns 503 unready.
        for provider in container.providers:
            cb = getattr(provider, "circuit_breaker", None)
            assert cb is not None
            for _ in range(3):
                await cb.record_failure()

        unready = await client.get("/health/readiness")
        assert unready.status_code == 503
        assert unready.json()["status"] == "unready"
        assert unready.json()["ready"] is False

    # Unhandled 500 exception is sanitized with zero stack-trace or secret leakage.
    class _ExplodingUseCase:
        async def execute(self, **_kwargs: Any) -> Any:
            raise RuntimeError("SUPER_SENSITIVE_DB_CREDENTIALS_LEAK")

    fastapi_app.state.list_branches_use_case = _ExplodingUseCase()
    transport_no_reraise = httpx.ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with httpx.AsyncClient(
        transport=transport_no_reraise, base_url="http://testserver"
    ) as client:
        err_500 = await client.get(
            "/api/v1/branches",
            headers={**AUTH_HEADERS, "X-Correlation-ID": "corr-500-safe"},
        )
        body_500 = _assert_problem_details(
            err_500,
            expected_status=500,
            expected_type_suffix="internal-error",
            expected_cid="corr-500-safe",
        )
        assert "SUPER_SENSITIVE_DB_CREDENTIALS_LEAK" not in err_500.text
        assert "Traceback" not in err_500.text
        assert body_500["detail"] == "An unexpected internal error occurred."


# ---------------------------------------------------------------------------
# 7. Contract-First OpenAPI 3.1 Alignment Verification
# ---------------------------------------------------------------------------


def test_openapi_yaml_contracts_align_with_fastapi_and_simulator_routes(
    wired_app: tuple[FastAPI, AppContainer],
) -> None:
    fastapi_app, _ = wired_app
    spec = yaml.safe_load((PROJECT_ROOT / "openapi/openapi.yaml").read_text(encoding="utf-8"))
    assert spec["openapi"] == "3.1.0"

    runtime_paths: dict[str, dict[str, Any]] = fastapi_app.openapi()["paths"]
    spec_paths: dict[str, dict[str, Any]] = spec["paths"]
    assert set(spec_paths.keys()) == set(runtime_paths.keys())
    for path, path_item in spec_paths.items():
        runtime_item = runtime_paths[path]
        assert set(path_item.keys()) == set(runtime_item.keys())
        for method, method_spec in path_item.items():
            assert method_spec["operationId"] == runtime_item[method]["operationId"]

    # Verify provider contracts also parse as OpenAPI 3.1.0 and align with simulator apps.
    provider_checks = [
        ("openapi/provider-a.yaml", provider_a_app),
        ("openapi/provider-b.yaml", provider_b_app),
        ("openapi/provider-c.yaml", provider_c_app),
    ]
    for contract_rel, sim_app in provider_checks:
        p_spec = yaml.safe_load((PROJECT_ROOT / contract_rel).read_text(encoding="utf-8"))
        assert p_spec["openapi"] == "3.1.0"
        sim_paths = set(sim_app.openapi()["paths"].keys())
        assert set(p_spec["paths"].keys()).issubset(sim_paths)
