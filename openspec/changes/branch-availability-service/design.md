# Design: Branch Availability Service

## Technical Approach

Contract-First (OpenAPI 3.1) FastAPI microservice following TorqueCheck's Hexagonal layout under `app/`: stdlib-only `domain/`, `Protocol` ports/services in `application/`, FastAPI/resilience/cache/repo adapters in `infrastructure/`, `openapi/` contracts, and three local simulators in `providers_sim/`.

## Architecture Decisions

|Area|Option|Tradeoff|Decision|
|---|---|---|---|
|BIAN URIs|`/api/v1/branches[/{branch_id}/availability]` vs verbose paths|Concise REST + OpenAPI `x-bian-*`|`/api/v1/branches` (Branch Location Management) & `/api/v1/branches/{branch_id}/availability` (Branch Location Operations)|
|Domain|Stdlib dataclasses vs Pydantic|Boundary mapping vs zero lock-in|Stdlib `app/domain/`; Pydantic v2 (`extra="forbid"`) in REST schemas|
|Partial Cache|Cache `PARTIAL` 45s vs skip|Outage load vs instant recovery|Cache `COMPLETE` (45s) & branches (600s); skip `PARTIAL`|
|Stampede|Global lock vs per-key `asyncio.Lock`|Contention vs key isolation|Per-key `asyncio.Lock` double-checked singleflight|
|XML Security|`xml.etree` vs `defusedxml`|Extra dep vs XXE/DTD defense|Mandatory `defusedxml.ElementTree.fromstring` (Provider B)|
|Resilience|Ad-hoc vs `httpx`+`tenacity`+CB|Small FSM vs deterministic faults|`2.0s` timeout, `tenacity` (3x jitter, transient), CB (`3` fails, `30s` recovery)|

## Data Flow

### Availability Scatter-Gather, Cache-Aside & Circuit Breaker

```mermaid
sequenceDiagram
    participant C as Client
    participant R as REST+Middlewares
    participant S as AvailabilityService
    participant Repo as BranchRepoPort
    participant Cache as CachePort
    participant P as Providers A/B/C
    C->>R: GET /api/v1/branches/{id}/availability?date&service_type (X-API-Key)
    R->>S: execute(branch_id, date, service_type)
    S->>Repo: find_by_id(branch_id)
    alt Missing
        Repo-->>S: None
        S-->>R: BranchNotFoundError (404 RFC7807)
    end
    S->>Cache: get_or_load(key, ttl=45s, should_cache=COMPLETE)
    alt HIT
        Cache-->>S: (BranchAvailability, hit=True, ttl)
    else MISS (per-key asyncio.Lock)
        par asyncio.gather
            S->>P: A(JSON)/B(XML+defusedxml)/C(Unstable) via CB+2s+3x retry
        end
        P-->>S: ProviderResult[OK|TIMEOUT|ERROR|CIRCUIT_OPEN]
        S->>S: Merge slots -> COMPLETE(3/3)|PARTIAL(1-2/3)|503(0/3)
    end
    R-->>C: 200 JSON + X-Cache, X-Cache-TTL, X-Response-Time-Ms, X-Correlation-ID
```

### Branch Directory Cache-Aside

```mermaid
sequenceDiagram
    participant C as Client
    participant R as REST+Middlewares
    participant S as BranchDirectoryService
    participant Cache as CachePort
    participant Repo as BranchRepoPort
    C->>R: GET /api/v1/branches?city&province&region&service_type (X-API-Key)
    R->>S: execute(city, province, region, service_type)
    S->>Cache: get_or_load(key, ttl=600s)
    alt MISS (per-key asyncio.Lock)
        Cache->>Repo: find_all(city, province, region, service_type)
        Repo-->>Cache: list[Branch]
    end
    R-->>C: 200 JSON + X-Cache, X-Cache-TTL, X-Response-Time-Ms
```

## Interfaces / Contracts

### Inbound Ports (`app/application/port/input/`)

```python
class GetBranchAvailabilityUseCase(Protocol):
    async def execute(
        self, branch_id: str, target_date: date, service_type: ServiceType
    ) -> QueryResult[BranchAvailability]: ...


class ListBranchesUseCase(Protocol):
    async def execute(
        self,
        *,
        city: str | None = None,
        province: str | None = None,
        region: Region | None = None,
        service_type: ServiceType | None = None,
    ) -> QueryResult[list[Branch]]: ...


class HealthCheckUseCase(Protocol):
    async def check_readiness(self) -> ReadinessStatus: ...


class CacheStatsUseCase(Protocol):
    def get_stats(self) -> CacheStats: ...
```

### Outbound Ports (`app/application/port/output/`)

```python
class BranchRepositoryPort(Protocol):
    async def find_by_id(self, branch_id: str) -> Branch | None: ...
    async def find_all(
        self,
        *,
        city: str | None = None,
        province: str | None = None,
        region: Region | None = None,
        service_type: ServiceType | None = None,
    ) -> list[Branch]: ...


class AvailabilityProviderPort(Protocol):
    provider_id: str

    async def fetch_availability(
        self, branch_id: str, target_date: date, service_type: ServiceType
    ) -> ProviderResult: ...
    async def check_health(self) -> bool: ...


class CachePort(Protocol):
    async def get(self, key: str) -> tuple[Any, int] | None: ...
    async def set(self, key: str, value: Any, ttl_seconds: int) -> None: ...
    async def get_or_load(
        self,
        key: str,
        ttl_seconds: int,
        loader: Callable[[], Awaitable[T]],
        should_cache: Callable[[T], bool] = lambda _: True,
    ) -> tuple[T, bool, int]: ...
    def stats(self) -> CacheStats: ...
```

### Endpoints, Contracts, RFC 7807 & Security

- **Contracts**: `openapi/openapi.yaml` (service OpenAPI 3.1) and `openapi/provider-{a,b,c}.yaml`.
- **Routes**: `GET /api/v1/branches` (`X-API-Key`, 600s), `GET /api/v1/branches/{branch_id}/availability` (`X-API-Key`, 45s `COMPLETE`), `GET /api/v1/cache/stats` (`X-API-Key`), `GET /health/{liveness,readiness}` (public).
- **RFC 7807 (`application/problem+json` + `correlation_id`)**: `401` `unauthorized`, `404` `branch-not-found`, `422` `validation-error`, `429` `rate-limit-exceeded` (+`Retry-After`), `503` `service-unavailable` (`AllProvidersFailedError`), `500` `internal-error` (`urn:pichincha:error:*`).
- **Security & Observability**: `hmac.compare_digest` `X-API-Key`, sliding-window rate limit (`60 rpm`), headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Strict-Transport-Security`, `Content-Security-Policy: default-src 'none'`, `Cache-Control: no-store`), `defusedxml`, strict Pydantic v2, `structlog` JSON (`X-Correlation-ID`).

## File Changes

|File|Action|Description|
|---|---|---|
|`pyproject.toml`, `.env.example`|Create|`uv`/`hatchling` (`packages = ["app"]`), deps, pytest/ruff|
|`openapi/{openapi,provider-a,provider-b,provider-c}.yaml`|Create|OpenAPI 3.1 service & provider contracts|
|`app/main.py`|Create|FastAPI factory, lifespan, middlewares, handlers, routers|
|`app/domain/type/{service_type,availability_status,region}.py`|Create|Stdlib enums (`ServiceType`, `AvailabilityStatus`, `ProviderStatus`, `Region`)|
|`app/domain/model/{branch,availability,cache,query_result}.py`|Create|Frozen stdlib dataclasses|
|`app/domain/exception/errors.py`|Create|Domain/integration exceptions|
|`app/application/port/input/{availability_use_case,branch_directory_use_case,health_use_case}.py`|Create|Inbound `Protocol`s|
|`app/application/port/output/{branch_repository,availability_provider,cache_port}.py`|Create|Outbound `Protocol`s|
|`app/application/service/{availability_service,branch_directory_service,observability_service}.py`|Create|Scatter-Gather, Cache-Aside, health/stats services|
|`app/infrastructure/config/{settings,logging,container}.py`|Create|`pydantic-settings`, `structlog` JSON, DI wiring|
|`app/infrastructure/exception/handlers.py`|Create|RFC 7807 `ProblemDetails` exception handlers|
|`app/infrastructure/input/adapter/rest/security.py`|Create|Constant-time `X-API-Key` dependency|
|`app/infrastructure/input/adapter/rest/middlewares/{correlation,rate_limit,security_headers}.py`|Create|Correlation-ID/timing, rate limiter, security headers|
|`app/infrastructure/input/adapter/rest/schemas/{common,branch,availability}.py`|Create|Strict Pydantic v2 schemas|
|`app/infrastructure/input/adapter/rest/routers/{branches,health}.py`|Create|BIAN branch/availability & health/stats routes|
|`app/infrastructure/output/adapter/repository/in_memory_branch_repository.py`|Create|Ecuador Banco Pichincha catalog|
|`app/infrastructure/output/adapter/cache/memory_cache.py`|Create|Monotonic TTL cache + per-key `asyncio.Lock` + stats|
|`app/infrastructure/output/adapter/provider/{circuit_breaker,base_http_provider,provider_a_adapter,provider_b_adapter,provider_c_adapter}.py`|Create|Async CB, `httpx`/`tenacity`, JSON/`defusedxml`/unstable adapters|
|`providers_sim/{provider_a,provider_b,provider_c,run_providers}.py`|Create|Ports `8001`–`8003` simulators + launcher|
|`tests/{unit,integration}/...`, `README.md`, `docs/SOLUCION.md`|Create|Tests (`>=80%`), English runbook, Spanish 7-question doc|

## Testing Strategy

|Layer|What to Test|Approach|
|---|---|---|
|Unit|Domain, `AvailabilityService` (`COMPLETE`/`PARTIAL`/503), `BranchDirectoryService`, `CircuitBreaker`, `MemoryCacheAdapter` TTL/singleflight, `defusedxml` XXE|`pytest`+`pytest-asyncio` with output-port fakes|
|Integration|Endpoints, `X-API-Key` 401, rate-limit 429, headers, RFC 7807 404/422/503, `X-Cache`/`X-Cache-TTL`, simulators|`httpx.AsyncClient`+`ASGITransport`|
|Gate|`>=80%` coverage & lint|`uv run pytest --cov=app --cov-fail-under=80`, `uv run ruff check .`|

## Threat Matrix

N/A — no CLI/hook routing, shell/subprocess, VCS/PR automation, executable-file classification, or OS process boundary; API security (XXE, auth, rate-limit, validation) is enforced in adapters.

## Migration / Rollout

No migration required (greenfield). Run `uv run python providers_sim/run_providers.py` then `uv run uvicorn app.main:app --port 8000`.

## Open Questions

None.
