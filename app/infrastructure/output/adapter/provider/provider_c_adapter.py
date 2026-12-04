"""Provider C adapter — Anti-Corruption Layer for flat unstable JSON availability items."""

from datetime import date, time
from typing import Any

import httpx

from app.domain.exception.errors import ProviderPayloadError
from app.domain.model.availability import AvailabilitySlot
from app.domain.type.availability_status import SlotStatus
from app.domain.type.service_type import ServiceType
from app.infrastructure.output.adapter.provider.base_http_provider import BaseHttpProvider
from app.infrastructure.output.adapter.provider.circuit_breaker import CircuitBreaker


class ProviderCAdapter(BaseHttpProvider):
    """Translates Provider C flat JSON items into domain AvailabilitySlots."""

    def __init__(
        self,
        *,
        base_url: str,
        http_client: httpx.AsyncClient,
        circuit_breaker: CircuitBreaker,
        connect_timeout_seconds: float = 1.0,
        read_timeout_seconds: float = 2.0,
        retry_max_attempts: int = 3,
        retry_base_delay_seconds: float = 0.15,
        retry_max_delay_seconds: float = 1.0,
    ) -> None:
        super().__init__(
            provider_id="provider-c",
            base_url=base_url,
            http_client=http_client,
            circuit_breaker=circuit_breaker,
            connect_timeout_seconds=connect_timeout_seconds,
            read_timeout_seconds=read_timeout_seconds,
            retry_max_attempts=retry_max_attempts,
            retry_base_delay_seconds=retry_base_delay_seconds,
            retry_max_delay_seconds=retry_max_delay_seconds,
        )

    def _build_request(
        self,
        branch_id: str,
        target_date: date,
        service_type: ServiceType | None,
    ) -> tuple[str, dict[str, str]]:
        params: dict[str, str] = {
            "branch_id": branch_id,
            "date": target_date.isoformat(),
        }
        if service_type is not None:
            params["service_type"] = service_type.value
        return "/provider-c/v1/appointments/availability", params

    def _parse_response(
        self,
        response: httpx.Response,
        branch_id: str,
        target_date: date,
    ) -> tuple[AvailabilitySlot, ...]:
        try:
            payload: Any = response.json()
        except ValueError as exc:
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider C returned invalid JSON.",
            ) from exc

        return self.parse_payload(payload)

    def parse_payload(self, payload: Any) -> tuple[AvailabilitySlot, ...]:
        """Parse Provider C flat JSON availability payload into AvailabilitySlots."""
        if not isinstance(payload, dict):
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider C payload must be a JSON object.",
            )

        items = payload.get("items")
        if not isinstance(items, list):
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider C payload missing 'items' list.",
            )

        slots: list[AvailabilitySlot] = []
        for item in items:
            slots.append(self._parse_item(item))

        return tuple(slots)

    def _parse_item(self, item: Any) -> AvailabilitySlot:
        if not isinstance(item, dict):
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider C item entry must be an object.",
            )
        try:
            slot_id = str(item["slot_ref"]).strip()
            service_type = ServiceType.from_raw(str(item["category"]))
            start_time = time.fromisoformat(str(item["start"]).strip())
            end_time = time.fromisoformat(str(item["end"]).strip())
            status = SlotStatus(str(item["availability"]).strip().upper())
            remaining = int(item["remaining"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider C item contains malformed slot attributes.",
            ) from exc

        if not slot_id or remaining < 0:
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider C item has invalid slot_ref or negative remaining count.",
            )

        return AvailabilitySlot(
            slot_id=slot_id,
            start_time=start_time,
            end_time=end_time,
            service_type=service_type,
            status=status,
            provider_id=self._provider_id,
            available_spots=remaining,
        )
