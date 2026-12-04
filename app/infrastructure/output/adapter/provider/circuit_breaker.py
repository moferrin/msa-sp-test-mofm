"""Async per-provider circuit breaker state machine (CLOSED / OPEN / HALF_OPEN)."""

import asyncio
import time
from collections.abc import Callable

from app.domain.exception.errors import ProviderCircuitOpenError
from app.domain.type.availability_status import CircuitState


class CircuitBreaker:
    """Independent per-provider async circuit breaker preventing cascading failures."""

    def __init__(
        self,
        *,
        provider_id: str,
        failure_threshold: int = 3,
        recovery_timeout_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._provider_id = provider_id
        self._failure_threshold = max(1, failure_threshold)
        self._recovery_timeout_seconds = max(0.01, recovery_timeout_seconds)
        self._clock = clock
        self._lock = asyncio.Lock()
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at: float | None = None
        self._half_open_in_flight = False

    @property
    def provider_id(self) -> str:
        """Identifier of the provider protected by this circuit breaker."""
        return self._provider_id

    @property
    def failure_count(self) -> int:
        """Number of consecutive failures recorded in the current window."""
        return self._failure_count

    @property
    def state(self) -> CircuitState:
        """Current effective circuit state (reflecting cooldown transitions to HALF_OPEN)."""
        if self._state == CircuitState.OPEN and self._cooldown_elapsed():
            return CircuitState.HALF_OPEN
        return self._state

    async def before_call(self) -> None:
        """Validate whether a provider call may proceed or fail fast with CIRCUIT_OPEN."""
        async with self._lock:
            if self._state == CircuitState.CLOSED:
                return

            if self._state == CircuitState.OPEN:
                if self._cooldown_elapsed():
                    self._state = CircuitState.HALF_OPEN
                    self._half_open_in_flight = True
                    return
                raise ProviderCircuitOpenError(
                    provider_id=self._provider_id,
                    reason=(
                        f"Circuit breaker for '{self._provider_id}' is OPEN; "
                        "failing fast without network I/O."
                    ),
                )

            # HALF_OPEN: allow only one recovery probe at a time.
            if self._half_open_in_flight:
                raise ProviderCircuitOpenError(
                    provider_id=self._provider_id,
                    reason=(
                        f"Circuit breaker for '{self._provider_id}' is HALF_OPEN "
                        "with a recovery probe already in flight."
                    ),
                )
            self._half_open_in_flight = True

    async def record_success(self) -> None:
        """Record a successful provider response and close the circuit."""
        async with self._lock:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._opened_at = None
            self._half_open_in_flight = False

    async def record_failure(self) -> None:
        """Record a failed provider response and open the circuit if threshold is reached."""
        async with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                self._opened_at = self._clock()
                self._half_open_in_flight = False
                self._failure_count = self._failure_threshold
                return

            self._failure_count += 1
            if self._failure_count >= self._failure_threshold:
                self._state = CircuitState.OPEN
                self._opened_at = self._clock()
                self._half_open_in_flight = False

    async def reset(self) -> None:
        """Manually reset the circuit breaker to CLOSED."""
        await self.record_success()

    def _cooldown_elapsed(self) -> bool:
        if self._opened_at is None:
            return False
        return (self._clock() - self._opened_at) >= self._recovery_timeout_seconds
