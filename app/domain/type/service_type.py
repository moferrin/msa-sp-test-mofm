"""Commercial branch servicing types."""

from enum import StrEnum


class ServiceType(StrEnum):
    """Supported commercial banking servicing categories at branches."""

    ACCOUNT_OPENING = "ACCOUNT_OPENING"
    CREDITS = "CREDITS"
    INVESTMENTS = "INVESTMENTS"

    @classmethod
    def from_raw(cls, value: str) -> "ServiceType":
        """Normalize and parse a raw string into a ServiceType."""
        normalized = value.strip().upper()
        try:
            return cls(normalized)
        except ValueError as exc:
            allowed = ", ".join(member.value for member in cls)
            raise ValueError(
                f"Unsupported service_type '{value}'. Allowed values: {allowed}."
            ) from exc
