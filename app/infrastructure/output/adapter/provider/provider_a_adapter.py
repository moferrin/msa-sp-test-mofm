"""Provider A adapter — Anti-Corruption Layer for nested JSON schedule payloads."""

from datetime import date, time
from typing import Any

import httpx

from app.domain.exception.errors import ProviderPayloadError
from app.domain.model.availability import AvailabilitySlot
from app.domain.type.availability_status import SlotStatus
from app.domain.type.service_type import ServiceType
from app.infrastructure.output.adapter.provider.base_http_provider import BaseHttpProvider
from app.infrastructure.output.adapter.provider.circuit_breaker import CircuitBreaker


class ProviderAAdapter(BaseHttpProvider):
    """Translates Provider A nested JSON schedule payloads into domain AvailabilitySlots."""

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
            provider_id="provider-a",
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
        return "/provider-a/v1/availability", params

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
                reason="Provider A returned invalid JSON.",
            ) from exc

        return self.parse_payload(payload)

    def parse_payload(self, payload: Any) -> tuple[AvailabilitySlot, ...]:
        """Parse a Provider A nested JSON document into normalized AvailabilitySlots."""
        if not isinstance(payload, dict):
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider A payload must be a JSON object.",
            )

        schedule = payload.get("schedule")
        if not isinstance(schedule, dict):
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider A payload missing 'schedule' object.",
            )

        services = schedule.get("services")
        if not isinstance(services, list):
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider A payload missing 'schedule.services' list.",
            )

        slots: list[AvailabilitySlot] = []
        for svc_entry in services:
            if not isinstance(svc_entry, dict):
                raise ProviderPayloadError(
                    provider_id=self._provider_id,
                    reason="Provider A service entry must be an object.",
                )
            raw_service = svc_entry.get("serviceCode")
            windows = svc_entry.get("windows")
            if not isinstance(raw_service, str) or not isinstance(windows, list):
                raise ProviderPayloadError(
                    provider_id=self._provider_id,
                    reason="Provider A service entry missing 'serviceCode' or 'windows'.",
                )
            try:
                service_type = ServiceType.from_raw(raw_service)
            except ValueError as exc:
                raise ProviderPayloadError(
                    provider_id=self._provider_id,
                    reason=f"Provider A returned unsupported serviceCode '{raw_service}'.",
                ) from exc

            for window in windows:
                slots.append(self._parse_window(window, service_type))

        return tuple(slots)

    def _parse_window(self, window: Any, service_type: ServiceType) -> AvailabilitySlot:
        if not isinstance(window, dict):
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider A window entry must be an object.",
            )
        try:
            slot_id = str(window["id"]).strip()
            start_time = time.fromisoformat(str(window["from"]).strip())
            end_time = time.fromisoformat(str(window["to"]).strip())
            status = SlotStatus(str(window["state"]).strip().upper())
            capacity = int(window["capacity"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider A window contains malformed slot attributes.",
            ) from exc

        if not slot_id or capacity < 0:
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider A window has invalid slot id or negative capacity.",
            )

        return AvailabilitySlot(
            slot_id=slot_id,
            start_time=start_time,
            end_time=end_time,
            service_type=service_type,
            status=status,
            provider_id=self._provider_id,
            available_spots=capacity,
        )
