"""Provider B adapter — XXE-safe XML Anti-Corruption Layer powered by defusedxml."""

from datetime import date, time
from typing import Any
from xml.etree.ElementTree import ParseError

import httpx
from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

from app.domain.exception.errors import ProviderPayloadError, ProviderXmlSecurityError
from app.domain.model.availability import AvailabilitySlot
from app.domain.type.availability_status import SlotStatus
from app.domain.type.service_type import ServiceType
from app.infrastructure.output.adapter.provider.base_http_provider import BaseHttpProvider
from app.infrastructure.output.adapter.provider.circuit_breaker import CircuitBreaker

_LEGACY_SERVICE_CODE_MAP: dict[str, ServiceType] = {
    "APERTURA_CTA": ServiceType.ACCOUNT_OPENING,
    "CRED_COM": ServiceType.CREDITS,
    "INV_BANC": ServiceType.INVESTMENTS,
}

_LEGACY_STATUS_MAP: dict[str, SlotStatus] = {
    "DISPONIBLE": SlotStatus.AVAILABLE,
    "LIMITADO": SlotStatus.LIMITED,
    "NO_DISPONIBLE": SlotStatus.UNAVAILABLE,
}


class ProviderBAdapter(BaseHttpProvider):
    """Translates Provider B XML responses into domain AvailabilitySlots using defusedxml."""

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
            provider_id="provider-b",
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
            "branch_code": branch_id,
            "target_date": target_date.isoformat(),
        }
        if service_type is not None:
            params["service_category"] = service_type.value
        return "/provider-b/v1/slots", params

    def _parse_response(
        self,
        response: httpx.Response,
        branch_id: str,
        target_date: date,
    ) -> tuple[AvailabilitySlot, ...]:
        return self.parse_xml_slots(response.content)

    def parse_xml_slots(self, raw_xml: str | bytes) -> tuple[AvailabilitySlot, ...]:
        """Parse Provider B XML safely with DTD and external entities strictly forbidden."""
        try:
            root = DefusedET.fromstring(
                raw_xml,
                forbid_dtd=True,
                forbid_entities=True,
                forbid_external=True,
            )
        except DefusedXmlException as exc:
            raise ProviderXmlSecurityError(
                provider_id=self._provider_id,
                reason="Provider B XML rejected due to forbidden DTD or entity declaration.",
            ) from exc
        except ParseError as exc:
            raise ProviderXmlSecurityError(
                provider_id=self._provider_id,
                reason="Provider B returned malformed XML.",
            ) from exc

        if root.tag != "BranchAvailabilityResponse":
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider B XML root element must be BranchAvailabilityResponse.",
            )

        slots_container = root.find("Slots")
        if slots_container is None:
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider B XML missing <Slots> container.",
            )

        parsed_slots: list[AvailabilitySlot] = []
        for slot_el in slots_container.findall("Slot"):
            parsed_slots.append(self._parse_slot_element(slot_el))

        return tuple(parsed_slots)

    def _parse_slot_element(self, slot_el: Any) -> AvailabilitySlot:
        slot_id = (slot_el.attrib.get("id") or "").strip()
        raw_service = (slot_el.attrib.get("serviceType") or "").strip().upper()
        raw_status = (slot_el.attrib.get("status") or "").strip().upper()
        raw_spots = (slot_el.attrib.get("availableSpots") or "").strip()

        start_el = slot_el.find("StartTime")
        end_el = slot_el.find("EndTime")
        raw_start = (start_el.text or "").strip() if start_el is not None else ""
        raw_end = (end_el.text or "").strip() if end_el is not None else ""

        if not slot_id or not raw_service or not raw_status or not raw_start or not raw_end:
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider B <Slot> element is missing required fields.",
            )

        service_type = _LEGACY_SERVICE_CODE_MAP.get(raw_service)
        if service_type is None:
            try:
                service_type = ServiceType.from_raw(raw_service)
            except ValueError as exc:
                raise ProviderPayloadError(
                    provider_id=self._provider_id,
                    reason=f"Provider B returned unsupported serviceType '{raw_service}'.",
                ) from exc

        status = _LEGACY_STATUS_MAP.get(raw_status)
        if status is None:
            try:
                status = SlotStatus(raw_status)
            except ValueError as exc:
                raise ProviderPayloadError(
                    provider_id=self._provider_id,
                    reason=f"Provider B returned unsupported slot status '{raw_status}'.",
                ) from exc

        try:
            start_time = time.fromisoformat(raw_start)
            end_time = time.fromisoformat(raw_end)
            available_spots = int(raw_spots)
        except ValueError as exc:
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider B <Slot> contains invalid time or availableSpots value.",
            ) from exc

        if available_spots < 0:
            raise ProviderPayloadError(
                provider_id=self._provider_id,
                reason="Provider B <Slot> availableSpots cannot be negative.",
            )

        return AvailabilitySlot(
            slot_id=slot_id,
            start_time=start_time,
            end_time=end_time,
            service_type=service_type,
            status=status,
            provider_id=self._provider_id,
            available_spots=available_spots,
        )
