"""External Provider C simulator — unstable flat JSON availability API (port 8003)."""

import asyncio
import os
import random
from datetime import date

from fastapi import FastAPI, Header, Query
from fastapi.responses import JSONResponse

VALID_SERVICES: tuple[str, ...] = ("ACCOUNT_OPENING", "CREDITS", "INVESTMENTS")

_FLAT_ITEMS: dict[str, tuple[tuple[str, str, str, int], ...]] = {
    "ACCOUNT_OPENING": (
        ("10:00", "10:30", "AVAILABLE", 2),
        ("15:00", "15:30", "LIMITED", 1),
    ),
    "CREDITS": (
        ("10:30", "11:00", "AVAILABLE", 2),
        ("14:30", "15:00", "LIMITED", 1),
    ),
    "INVESTMENTS": (
        ("12:00", "12:30", "AVAILABLE", 3),
        ("16:00", "16:30", "LIMITED", 1),
    ),
}


def _default_mode() -> str:
    return os.getenv("PROVIDER_C_MODE", "normal").strip().lower()


def _default_fail_rate() -> float:
    raw = os.getenv("PROVIDER_C_FAIL_RATE", "0.25")
    try:
        return min(1.0, max(0.0, float(raw)))
    except ValueError:
        return 0.25


def _delay_bounds_ms() -> tuple[int, int]:
    min_ms = int(os.getenv("PROVIDER_C_MIN_DELAY_MS", "120"))
    max_ms = int(os.getenv("PROVIDER_C_MAX_DELAY_MS", "280"))
    return max(0, min_ms), max(0, max_ms)


def _timeout_delay_seconds() -> float:
    return max(0.1, float(os.getenv("PROVIDER_C_TIMEOUT_DELAY_SECONDS", "3.5")))


def create_app() -> FastAPI:
    """Create the FastAPI application simulating External Provider C."""
    sim_app = FastAPI(
        title="External Provider C — Unstable JSON Availability API",
        version="1.0.0",
    )
    flaky_counter = {"count": 0}

    @sim_app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "provider": "provider-c"}

    @sim_app.get("/provider-c/v1/appointments/availability")
    async def get_availability(
        branch_id: str = Query(..., min_length=1),
        target_date: date = Query(..., alias="date"),
        service_type: str | None = Query(default=None),
        mode: str | None = Query(default=None),
        fail_rate: float | None = Query(default=None, ge=0.0, le=1.0),
        delay_ms: int | None = Query(default=None, ge=0, le=15000),
        x_correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
    ) -> JSONResponse:
        effective_mode = (mode or _default_mode()).strip().lower()
        effective_fail_rate = _default_fail_rate() if fail_rate is None else fail_rate
        headers = {"X-Correlation-ID": x_correlation_id} if x_correlation_id else {}

        if delay_ms is not None:
            if delay_ms > 0:
                await asyncio.sleep(delay_ms / 1000.0)
        elif effective_mode == "timeout":
            await asyncio.sleep(_timeout_delay_seconds())
        else:
            min_ms, max_ms = _delay_bounds_ms()
            if max_ms > 0:
                await asyncio.sleep(random.uniform(min_ms, max(min_ms, max_ms)) / 1000.0)

        if effective_mode == "always_502":
            return JSONResponse(
                status_code=502,
                headers=headers,
                content={
                    "error": "bad_gateway",
                    "message": "Simulated Provider C 502 Bad Gateway fault.",
                },
            )
        if effective_mode == "always_503":
            return JSONResponse(
                status_code=503,
                headers=headers,
                content={
                    "error": "service_unavailable",
                    "message": "Simulated Provider C 503 Service Unavailable fault.",
                },
            )
        if effective_mode == "always_504":
            return JSONResponse(
                status_code=504,
                headers=headers,
                content={
                    "error": "gateway_timeout",
                    "message": "Simulated Provider C 504 Gateway Timeout fault.",
                },
            )
        if effective_mode == "flaky":
            flaky_counter["count"] += 1
            if flaky_counter["count"] % 3 != 0:
                return JSONResponse(
                    status_code=503,
                    headers=headers,
                    content={
                        "error": "transient_overload",
                        "message": "Simulated Provider C transient 503 failure.",
                    },
                )
        elif (
            effective_mode == "normal"
            and effective_fail_rate > 0.0
            and random.random() < effective_fail_rate
        ):
            fault_status = random.choice((502, 503, 504))
            return JSONResponse(
                status_code=fault_status,
                headers=headers,
                content={
                    "error": "upstream_fault",
                    "message": f"Simulated Provider C transient HTTP {fault_status} fault.",
                },
            )

        normalized_branch = branch_id.strip().upper()
        if not normalized_branch:
            return JSONResponse(
                status_code=400,
                headers=headers,
                content={"error": "invalid_branch", "message": "branch_id must not be blank."},
            )

        if service_type is not None:
            normalized_service = service_type.strip().upper()
            if normalized_service not in VALID_SERVICES:
                return JSONResponse(
                    status_code=400,
                    headers=headers,
                    content={
                        "error": "invalid_service_type",
                        "message": f"Unsupported service_type '{service_type}'.",
                    },
                )
            selected_services: tuple[str, ...] = (normalized_service,)
        else:
            selected_services = VALID_SERVICES

        compact_branch = normalized_branch.replace("-", "")
        items = [
            {
                "slot_ref": f"PC-{compact_branch}-{svc[:3]}-{start.replace(':', '')}",
                "category": svc,
                "start": start,
                "end": end,
                "availability": availability,
                "remaining": remaining,
            }
            for svc in selected_services
            for start, end, availability, remaining in _FLAT_ITEMS[svc]
        ]

        return JSONResponse(
            status_code=200,
            headers=headers,
            content={
                "source": "provider-c",
                "branch_id": normalized_branch,
                "query_date": target_date.isoformat(),
                "items": items,
            },
        )

    return sim_app


app = create_app()
