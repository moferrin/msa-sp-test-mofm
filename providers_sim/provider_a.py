"""External Provider A simulator — fast, reliable nested JSON availability API (port 8001)."""

import asyncio
import os
import random
from datetime import date

from fastapi import FastAPI, Header, Query
from fastapi.responses import JSONResponse

VALID_SERVICES: tuple[str, ...] = ("ACCOUNT_OPENING", "CREDITS", "INVESTMENTS")

_SERVICE_WINDOWS: dict[str, tuple[tuple[str, str, str, int], ...]] = {
    "ACCOUNT_OPENING": (
        ("08:30", "09:00", "AVAILABLE", 4),
        ("10:30", "11:00", "AVAILABLE", 3),
        ("14:00", "14:30", "LIMITED", 1),
    ),
    "CREDITS": (
        ("09:00", "09:30", "AVAILABLE", 3),
        ("11:30", "12:00", "LIMITED", 1),
        ("15:00", "15:30", "AVAILABLE", 2),
    ),
    "INVESTMENTS": (
        ("09:30", "10:00", "AVAILABLE", 2),
        ("13:30", "14:00", "AVAILABLE", 2),
    ),
}


def _delay_bounds_ms() -> tuple[int, int]:
    min_ms = int(os.getenv("PROVIDER_A_MIN_DELAY_MS", "20"))
    max_ms = int(os.getenv("PROVIDER_A_MAX_DELAY_MS", "40"))
    return max(0, min_ms), max(0, max_ms)


def create_app() -> FastAPI:
    """Create the FastAPI application simulating External Provider A."""
    sim_app = FastAPI(
        title="External Provider A — Fast Nested JSON Availability API",
        version="1.0.0",
    )

    @sim_app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "provider": "provider-a"}

    @sim_app.get("/provider-a/v1/availability")
    async def get_availability(
        branch_id: str = Query(..., min_length=1),
        target_date: date = Query(..., alias="date"),
        service_type: str | None = Query(default=None),
        x_correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
    ) -> JSONResponse:
        min_ms, max_ms = _delay_bounds_ms()
        if max_ms > 0:
            delay = random.uniform(min_ms, max(min_ms, max_ms)) / 1000.0
            await asyncio.sleep(delay)

        normalized_branch = branch_id.strip().upper()
        if not normalized_branch:
            return JSONResponse(
                status_code=400,
                content={"error": "invalid_branch", "message": "branch_id must not be blank."},
            )

        if service_type is not None:
            normalized_service = service_type.strip().upper()
            if normalized_service not in VALID_SERVICES:
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": "invalid_service_type",
                        "message": f"Unsupported service_type '{service_type}'.",
                    },
                )
            selected_services: tuple[str, ...] = (normalized_service,)
        else:
            selected_services = VALID_SERVICES

        services_payload: list[dict[str, object]] = []
        compact_branch = normalized_branch.replace("-", "")
        for svc in selected_services:
            windows = [
                {
                    "id": f"PA-{compact_branch}-{svc[:3]}-{start.replace(':', '')}",
                    "from": start,
                    "to": end,
                    "state": state,
                    "capacity": capacity,
                }
                for start, end, state, capacity in _SERVICE_WINDOWS[svc]
            ]
            services_payload.append({"serviceCode": svc, "windows": windows})

        headers = {"X-Correlation-ID": x_correlation_id} if x_correlation_id else {}
        return JSONResponse(
            status_code=200,
            headers=headers,
            content={
                "provider": "provider-a",
                "branch": {
                    "code": normalized_branch,
                    "date": target_date.isoformat(),
                },
                "schedule": {
                    "services": services_payload,
                },
            },
        )

    return sim_app


app = create_app()
