"""Ecuadorian geographic region enum for Banco Pichincha branches."""

from enum import StrEnum


class Region(StrEnum):
    """Geographic regions of Ecuador."""

    COSTA = "COSTA"
    SIERRA = "SIERRA"
    ORIENTE = "ORIENTE"
    GALAPAGOS = "GALAPAGOS"

    @classmethod
    def from_raw(cls, value: str) -> "Region":
        """Normalize and parse a raw region string case-insensitively."""
        normalized = value.strip().upper()
        try:
            return cls(normalized)
        except ValueError as exc:
            allowed = ", ".join(member.value for member in cls)
            raise ValueError(f"Unsupported region '{value}'. Allowed values: {allowed}.") from exc
