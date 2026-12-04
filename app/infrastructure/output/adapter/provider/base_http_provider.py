"""Resilient base HTTP provider with httpx timeouts, tenacity retries, and circuit breaker."""

import time
from abc import ABC, abstractmethod
from datetime import date

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from app.domain.exception.errors import (
    ProviderCircuitOpenError,
    ProviderPayloadError,
    ProviderXmlSecurityError,
)
from app.domain.model.availability import AvailabilitySlot, ProviderResult
from app.domain.type.availability_status import CircuitState, ProviderStatus
from app.domain.type.service_type import ServiceType
from app.infrastructure.config.logging import get_correlation_id, get_logger
from app.infrastructure.output.adapter.provider.circuit_breaker import CircuitBreaker

RETRYABLE_HTTP_STATUS_CODES: frozenset[int] = frozenset({500, 502, 503, 504})


class _RetryableProviderError(Exception):
    """Internal marker for transient transport, timeout, or 5xx errors."""


class _RetryableTimeoutError(_RetryableProviderError):
    """Internal marker for httpx timeout failures."""


class _RetryableHttpStatusError(_RetryableProviderError):
    """Internal marker for retryable 5xx upstream HTTP responses."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"Upstream returned HTTP {status_code}")


class _NonRetryableHttpStatusError(Exception):
    """Internal marker for deterministic 4xx client errors (NEVER retried)."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"Upstream rejected request with HTTP {status_code}")


class BaseHttpProvider(ABC):
    """Base adapter implementing AvailabilityProviderPort with timeouts, retries, and CB."""

    def __init__(
        self,
        *,
        provider_id: str,
        base_url: str,
        http_client: httpx.AsyncClient,
        circuit_breaker: CircuitBreaker,
        connect_timeout_seconds: float = 1.0,
        read_timeout_seconds: float = 2.0,
        retry_max_attempts: int = 3,
        retry_base_delay_seconds: float = 0.15,
        retry_max_delay_seconds: float = 1.0,
    ) -> None:
        self._provider_id = provider_id
        self._base_url = base_url.rstrip("/")
        self._http_client = http_client
        self._circuit_breaker = circuit_breaker
        self._connect_timeout = connect_timeout_seconds
        self._read_timeout = read_timeout_seconds
        self._retry_max_attempts = max(1, retry_max_attempts)
        self._retry_base_delay = max(0.0, retry_base_delay_seconds)
        self._retry_max_delay = max(self._retry_base_delay, retry_max_delay_seconds)
        self._logger = get_logger(f"provider.{provider_id}")

    @property
    def provider_id(self) -> str:
        """Stable identifier for this external provider."""
        return self._provider_id

    @property
    def provider_name(self) -> str:
        """Human-friendly alias for provider_id."""
        return self._provider_id

    @property
    def circuit_state(self) -> CircuitState:
        """Current state of this provider's circuit breaker."""
        return self._circuit_breaker.state

    @property
    def circuit_breaker(self) -> CircuitBreaker:
        """Expose the per-provider circuit breaker instance."""
        return self._circuit_breaker

    @abstractmethod
    def _build_request(
        self,
        branch_id: str,
        target_date: date,
        service_type: ServiceType | None,
    ) -> tuple[str, dict[str, str]]:
        """Return (relative_path, query_params) for the upstream availability endpoint."""

    @abstractmethod
    def _parse_response(
        self,
        response: httpx.Response,
        branch_id: str,
        target_date: date,
    ) -> tuple[AvailabilitySlot, ...]:
        """Translate provider-specific wire payload into normalized domain AvailabilitySlots."""

    async def fetch_availability(
        self,
        branch_id: str,
        target_date: date,
        service_type: ServiceType | None = None,
    ) -> ProviderResult:
        """Query the upstream provider with circuit breaker, timeout, and bounded retries."""
        started_at = time.perf_counter()

        try:
            await self._circuit_breaker.before_call()
        except ProviderCircuitOpenError as exc:
            latency_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
            self._logger.warning(
                "provider_circuit_open",
                provider_id=self._provider_id,
                branch_id=branch_id,
                latency_ms=latency_ms,
            )
            return ProviderResult(
                provider_id=self._provider_id,
                status=ProviderStatus.CIRCUIT_OPEN,
                error_message=exc.reason,
                latency_ms=latency_ms,
            )

        path, params = self._build_request(branch_id, target_date, service_type)
        url = f"{self._base_url}{path}"
        headers = self._build_headers()
        timeout = httpx.Timeout(
            connect=self._connect_timeout,
            read=self._read_timeout,
            write=self._read_timeout,
            pool=self._connect_timeout,
        )

        try:
            slots = await self._execute_with_retry(
                url=url,
                params=params,
                headers=headers,
                timeout=timeout,
                branch_id=branch_id,
                target_date=target_date,
            )
        except _RetryableTimeoutError:
            await self._circuit_breaker.record_failure()
            latency_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
            self._logger.warning(
                "provider_timeout",
                provider_id=self._provider_id,
                branch_id=branch_id,
                latency_ms=latency_ms,
            )
            return ProviderResult(
                provider_id=self._provider_id,
                status=ProviderStatus.TIMEOUT,
                error_message=(
                    f"Provider '{self._provider_id}' timed out after {self._read_timeout:.1f}s."
                ),
                latency_ms=latency_ms,
            )
        except _RetryableHttpStatusError as exc:
            await self._circuit_breaker.record_failure()
            latency_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
            self._logger.warning(
                "provider_http_5xx",
                provider_id=self._provider_id,
                branch_id=branch_id,
                status_code=exc.status_code,
                latency_ms=latency_ms,
            )
            return ProviderResult(
                provider_id=self._provider_id,
                status=ProviderStatus.ERROR,
                error_message=(
                    f"Provider '{self._provider_id}' returned transient HTTP {exc.status_code}."
                ),
                latency_ms=latency_ms,
            )
        except _RetryableProviderError:
            await self._circuit_breaker.record_failure()
            latency_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
            self._logger.warning(
                "provider_transport_error",
                provider_id=self._provider_id,
                branch_id=branch_id,
                latency_ms=latency_ms,
            )
            return ProviderResult(
                provider_id=self._provider_id,
                status=ProviderStatus.ERROR,
                error_message=f"Provider '{self._provider_id}' is unreachable.",
                latency_ms=latency_ms,
            )
        except _NonRetryableHttpStatusError as exc:
            latency_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
            self._logger.warning(
                "provider_http_4xx",
                provider_id=self._provider_id,
                branch_id=branch_id,
                status_code=exc.status_code,
                latency_ms=latency_ms,
            )
            return ProviderResult(
                provider_id=self._provider_id,
                status=ProviderStatus.ERROR,
                error_message=(
                    f"Provider '{self._provider_id}' rejected request with HTTP {exc.status_code}."
                ),
                latency_ms=latency_ms,
            )
        except ProviderXmlSecurityError as exc:
            await self._circuit_breaker.record_failure()
            latency_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
            self._logger.error(
                "provider_xml_security_violation",
                provider_id=self._provider_id,
                branch_id=branch_id,
                latency_ms=latency_ms,
            )
            return ProviderResult(
                provider_id=self._provider_id,
                status=ProviderStatus.ERROR,
                error_message=exc.reason,
                latency_ms=latency_ms,
            )
        except ProviderPayloadError as exc:
            await self._circuit_breaker.record_failure()
            latency_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
            self._logger.error(
                "provider_payload_invalid",
                provider_id=self._provider_id,
                branch_id=branch_id,
                latency_ms=latency_ms,
            )
            return ProviderResult(
                provider_id=self._provider_id,
                status=ProviderStatus.ERROR,
                error_message=exc.reason,
                latency_ms=latency_ms,
            )

        await self._circuit_breaker.record_success()
        latency_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
        self._logger.info(
            "provider_fetch_succeeded",
            provider_id=self._provider_id,
            branch_id=branch_id,
            slots_count=len(slots),
            latency_ms=latency_ms,
        )
        return ProviderResult(
            provider_id=self._provider_id,
            status=ProviderStatus.OK,
            slots=slots,
            latency_ms=latency_ms,
        )

    async def check_health(self) -> bool:
        """Probe upstream provider /health endpoint without tripping retries."""
        url = f"{self._base_url}/health"
        timeout = httpx.Timeout(
            connect=min(self._connect_timeout, 1.0),
            read=min(self._read_timeout, 1.0),
            write=1.0,
            pool=1.0,
        )
        try:
            response = await self._http_client.get(
                url,
                headers=self._build_headers(),
                timeout=timeout,
            )
            return response.status_code == 200
        except httpx.HTTPError:
            return False

    async def _execute_with_retry(
        self,
        *,
        url: str,
        params: dict[str, str],
        headers: dict[str, str],
        timeout: httpx.Timeout,
        branch_id: str,
        target_date: date,
    ) -> tuple[AvailabilitySlot, ...]:
        retrying = AsyncRetrying(
            stop=stop_after_attempt(self._retry_max_attempts),
            wait=wait_exponential_jitter(
                initial=self._retry_base_delay,
                max=self._retry_max_delay,
            ),
            retry=retry_if_exception_type(_RetryableProviderError),
            reraise=True,
        )
        async for attempt in retrying:
            with attempt:
                try:
                    response = await self._http_client.get(
                        url,
                        params=params,
                        headers=headers,
                        timeout=timeout,
                    )
                except httpx.TimeoutException as exc:
                    raise _RetryableTimeoutError() from exc
                except httpx.TransportError as exc:
                    raise _RetryableProviderError("Transport error") from exc

                status = response.status_code
                if status in RETRYABLE_HTTP_STATUS_CODES or status >= 500:
                    raise _RetryableHttpStatusError(status)
                if 400 <= status < 500:
                    raise _NonRetryableHttpStatusError(status)
                if status != 200:
                    raise ProviderPayloadError(
                        provider_id=self._provider_id,
                        reason=f"Unexpected HTTP status {status} from provider.",
                    )

                return self._parse_response(response, branch_id, target_date)

        raise ProviderPayloadError(
            provider_id=self._provider_id,
            reason="Retry loop exited without a response.",
        )

    @staticmethod
    def _build_headers() -> dict[str, str]:
        headers: dict[str, str] = {}
        correlation_id = get_correlation_id()
        if correlation_id:
            headers["X-Correlation-ID"] = correlation_id
        return headers
