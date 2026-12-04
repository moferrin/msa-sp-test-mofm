"""External Provider B simulator — legacy XML availability API (port 8002)."""

import asyncio
import os
import random
from datetime import date
from xml.sax.saxutils import escape

from fastapi import FastAPI, Header, Query, Response

VALID_SERVICES: tuple[str, ...] = ("ACCOUNT_OPENING", "CREDITS", "INVESTMENTS")

LEGACY_SERVICE_TO_CANONICAL: dict[str, str] = {
    "APERTURA_CTA": "ACCOUNT_OPENING",
    "CRED_COM": "CREDITS",
    "INV_BANC": "INVESTMENTS",
}
CANONICAL_TO_LEGACY_SERVICE: dict[str, str] = {
    canonical: legacy for legacy, canonical in LEGACY_SERVICE_TO_CANONICAL.items()
}

BRANCH_LEGACY_ALIASES: dict[str, str] = {
    "UIO-01": "BR-001",
    "GYE-01": "BR-002",
    "CUE-01": "BR-003",
    "MAN-01": "BR-004",
}

_XML_SLOTS: dict[str, tuple[tuple[str, str, str, int], ...]] = {
    "ACCOUNT_OPENING": (
        ("09:30", "10:00", "AVAILABLE", 2),
        ("14:30", "15:00", "LIMITED", 1),
    ),
    "CREDITS": (
        ("10:00", "10:30", "AVAILABLE", 3),
        ("13:00", "13:30", "AVAILABLE", 2),
    ),
    "INVESTMENTS": (
        ("11:00", "11:30", "LIMITED", 1),
        ("15:30", "16:00", "AVAILABLE", 2),
    ),
}


def _delay_bounds_ms() -> tuple[int, int]:
    min_ms = int(os.getenv("PROVIDER_B_MIN_DELAY_MS", "80"))
    max_ms = int(os.getenv("PROVIDER_B_MAX_DELAY_MS", "140"))
    return max(0, min_ms), max(0, max_ms)


def _use_legacy_codes() -> bool:
    return os.getenv("PROVIDER_B_LEGACY_CODES", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def create_app() -> FastAPI:
    """Create the FastAPI application simulating External Provider B (XML)."""
    sim_app = FastAPI(
        title="External Provider B — Legacy XML Availability API",
        version="1.0.0",
    )

    @sim_app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "provider": "provider-b"}

    @sim_app.get("/provider-b/v1/slots")
    async def get_slots(
        branch_code: str = Query(..., min_length=1),
        target_date: date = Query(...),
        service_category: str | None = Query(default=None),
        legacy_codes: bool | None = Query(default=None),
        x_correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
    ) -> Response:
        min_ms, max_ms = _delay_bounds_ms()
        if max_ms > 0:
            delay = random.uniform(min_ms, max(min_ms, max_ms)) / 1000.0
            await asyncio.sleep(delay)

        raw_branch = branch_code.strip().upper()
        normalized_branch = BRANCH_LEGACY_ALIASES.get(raw_branch, raw_branch)
        if not normalized_branch:
            error_xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Error code="INVALID_BRANCH">branch_code must not be blank.</Error>'
            )
            return Response(content=error_xml, status_code=400, media_type="application/xml")

        if service_category is not None:
            raw_service = service_category.strip().upper()
            canonical_service = LEGACY_SERVICE_TO_CANONICAL.get(raw_service, raw_service)
            if canonical_service not in VALID_SERVICES:
                error_xml = (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    f'<Error code="INVALID_SERVICE">'
                    f"Unsupported service_category '{escape(service_category)}'."
                    "</Error>"
                )
                return Response(content=error_xml, status_code=400, media_type="application/xml")
            selected_services: tuple[str, ...] = (canonical_service,)
        else:
            selected_services = VALID_SERVICES

        emit_legacy = _use_legacy_codes() if legacy_codes is None else legacy_codes
        compact_branch = normalized_branch.replace("-", "")
        slot_elements: list[str] = []
        for svc in selected_services:
            wire_service = CANONICAL_TO_LEGACY_SERVICE[svc] if emit_legacy else svc
            for start, end, status, spots in _XML_SLOTS[svc]:
                slot_id = f"PB-{compact_branch}-{svc[:3]}-{start.replace(':', '')}"
                slot_elements.append(
                    f'    <Slot id="{escape(slot_id)}" '
                    f'serviceType="{escape(wire_service)}" '
                    f'status="{escape(status)}" '
                    f'availableSpots="{spots}">\n'
                    f"      <StartTime>{escape(start)}</StartTime>\n"
                    f"      <EndTime>{escape(end)}</EndTime>\n"
                    f"    </Slot>"
                )

        slots_body = "\n".join(slot_elements)
        xml_doc = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<BranchAvailabilityResponse provider="provider-b" '
            f'branchCode="{escape(normalized_branch)}" '
            f'date="{escape(target_date.isoformat())}">\n'
            f"  <Slots>\n{slots_body}\n  </Slots>\n"
            "</BranchAvailabilityResponse>"
        )

        headers = {"X-Correlation-ID": x_correlation_id} if x_correlation_id else {}
        return Response(
            content=xml_doc,
            status_code=200,
            media_type="application/xml",
            headers=headers,
        )

    return sim_app


app = create_app()
