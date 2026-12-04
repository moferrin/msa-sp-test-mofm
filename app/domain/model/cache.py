"""Cache telemetry domain model."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CacheStats:
    """Snapshot of in-memory Cache-Aside operational metrics."""

    hits: int
    misses: int
    evictions: int
    entries: int

    @property
    def hit_rate(self) -> float:
        """Compute cache hit ratio in [0.0, 1.0]."""
        total = self.hits + self.misses
        if total == 0:
            return 0.0
        return round(self.hits / total, 4)
