# Banco Pichincha — Branch Availability Service (`msa-sp-test-mofm`)

BIAN-aligned, Contract-First FastAPI microservice for discovering enabled Banco Pichincha commercial branches (**Branch Location Management**) and querying consolidated commercial servicing availability (**Branch Location Operations**) across three heterogeneous external providers with Scatter-Gather aggregation, resilience, differentiated-TTL caching, and RFC 7807 error governance.

> For the detailed architectural rationale and evaluation answers (in Spanish), see [docs/SOLUCION.md](docs/SOLUCION.md).

---

## Architecture Overview

The service follows **Hexagonal Architecture (Ports & Adapters)** with strict compile-time/AST-verified dependency boundaries:

- **Domain (`app/domain/`)**: Pure Python standard library only (`dataclasses`, `enum`, `datetime`). Zero framework, HTTP, XML, or validation library imports.
- **Application (`app/application/`)**: Inbound use-case `Protocol` ports, outbound repository/provider/cache `Protocol` ports, and pure orchestration services (`AvailabilityService`, `BranchDirectoryService`, `ObservabilityService`).
- **Infrastructure (`app/infrastructure/`)**:
  - **Input adapters (`input/adapter/rest/`)**: FastAPI routers, strict Pydantic v2 DTOs (`extra="forbid"`), constant-time `X-API-Key` security, pure-ASGI middlewares (`CorrelationMiddleware`, `SecurityHeadersMiddleware`, `RateLimitMiddleware`), and RFC 7807 `ProblemDetails` exception handlers.
  - **Output adapters (`output/adapter/`)**: Ecuadorian commercial branch catalog (`InMemoryBranchRepository`), monotonic TTL Cache-Aside with per-key `asyncio.Lock` singleflight (`MemoryCacheAdapter`), and resilient external provider adapters (`ProviderAAdapter`, `ProviderBAdapter` with `defusedxml`, `ProviderCAdapter`) backed by per-provider `CircuitBreaker` instances and `tenacity` bounded retries.
- **Local Simulators (`providers_sim/`)**: Three independent FastAPI HTTP services (`8001`–`8003`) simulating heterogeneous wire formats and fault modes.

### Project Structure

```text
.
├── openapi/
│   ├── openapi.yaml                  # OpenAPI 3.1.0 public API contract (x-bian-* metadata)
│   ├── provider-a.yaml               # Provider A contract (fast nested JSON, port 8001)
│   ├── provider-b.yaml               # Provider B contract (legacy XML, port 8002)
│   └── provider-c.yaml               # Provider C contract (unstable flat JSON, port 8003)
├── app/
│   ├── main.py                       # FastAPI factory, lifespan, middleware stack, wiring
│   ├── domain/                       # Pure Python stdlib types, frozen models, exceptions
│   │   ├── type/                     # ServiceType, Region, AvailabilityStatus, SlotStatus, CircuitState
│   │   ├── model/                    # Branch, AvailabilitySlot, BranchAvailability, CacheStats, QueryResult
│   │   └── exception/                # Domain and provider integration exceptions
│   ├── application/
│   │   ├── port/input/               # Inbound use-case Protocols
│   │   ├── port/output/              # Outbound repository, provider, and cache Protocols
│   │   └── service/                  # AvailabilityService, BranchDirectoryService, ObservabilityService
│   └── infrastructure/
│       ├── config/                   # pydantic-settings, secret-safe structlog JSON, AppContainer
│       ├── exception/                # RFC 7807 ProblemDetails builder and FastAPI handlers
│       ├── input/adapter/rest/       # Routers, schemas, security, dependencies, ASGI middlewares
│       └── output/adapter/           # InMemoryBranchRepository, MemoryCacheAdapter, Providers A/B/C + CB
├── providers_sim/
│   ├── provider_a.py                 # Port 8001: fast nested JSON schedule provider
│   ├── provider_b.py                 # Port 8002: legacy XML provider (canonical + Spanish legacy codes)
│   ├── provider_c.py                 # Port 8003: unstable flat JSON provider (fault & latency modes)
│   └── run_providers.py              # Single-process launcher for all 3 simulators
├── tests/
│   ├── conftest.py                   # Shared fixtures & MultiAsgiTransport router
│   ├── unit/                         # Domain, AST purity, services, cache, CB, ACL, XXE tests
│   └── api/                          # End-to-end ASGI API & OpenAPI contract alignment tests
├── docs/
│   └── SOLUCION.md                   # Complete 7-section architectural solution document (Spanish)
├── pyproject.toml                    # uv / hatchling config, dependencies, pytest, ruff
└── .env.example                      # Documented environment variables
```

---

## Prerequisites

- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/)** package and project manager

---

## Setup

```bash
# 1. Create local environment file (optional — sensible development defaults are built in)
cp .env.example .env

# 2. Install runtime and development dependencies
uv sync
```

---

## Running Locally

### 1. Start the three simulated external providers (Terminal 1)

```bash
uv run python providers_sim/run_providers.py
```

This starts all three HTTP simulators concurrently:

| Provider | URL | Wire Format | Profile |
|---|---|---|---|
| Provider A | `http://127.0.0.1:8001` | Nested JSON | Fast, stable (20–40 ms) |
| Provider B | `http://127.0.0.1:8002` | Legacy XML | XML document parsed via `defusedxml` (80–140 ms) |
| Provider C | `http://127.0.0.1:8003` | Flat JSON | Unstable (configurable 5xx faults / latency spikes) |

### 2. Start the microservice (Terminal 2)

```bash
uv run uvicorn app.main:app --reload --port 8000
```

Interactive OpenAPI documentation is available at `http://localhost:8000/docs` (contract source of truth: `openapi/openapi.yaml`).

---

## API Usage Examples (`curl`)

Default development API key from `.env.example`: `pichincha-dev-key-001`.

### List enabled branches with geographic and service filters

```bash
curl -i -H "X-API-Key: pichincha-dev-key-001" \
  "http://localhost:8000/api/v1/branches?city=Quito&service_type=CREDITS"
```

### Retrieve a single branch by ID

```bash
curl -i -H "X-API-Key: pichincha-dev-key-001" \
  "http://localhost:8000/api/v1/branches/BR-001"
```

### Query commercial servicing availability (Scatter-Gather across Providers A, B, and C)

```bash
curl -i \
  -H "X-API-Key: pichincha-dev-key-001" \
  -H "X-Correlation-ID: demo-corr-001" \
  "http://localhost:8000/api/v1/branches/BR-001/availability?date=2026-12-10&service_type=CREDITS"
```

Omit `service_type` to aggregate all commercial service types supported by that branch.

### Health probes (public, no API key required) & cache telemetry

```bash
curl -i "http://localhost:8000/health/liveness"
curl -i "http://localhost:8000/health/readiness"
curl -i -H "X-API-Key: pichincha-dev-key-001" "http://localhost:8000/api/v1/cache/stats"
```

---

## Cache & Resilience Demo

### 1. Differentiated-TTL Cache-Aside (`MISS` → `HIT`)

Run the same availability query twice within 45 seconds and inspect response headers:

- **1st request**: `X-Cache: MISS`, `X-Cache-TTL: 45`, `X-Cache-Backend: memory`, `X-Response-Time-Ms: <ms>`
- **2nd request**: `X-Cache: HIT`, `X-Cache-TTL: <remaining>`, sub-millisecond latency with zero upstream provider calls

Branch directory queries (`/api/v1/branches`) use a **600-second TTL** (`X-Cache-TTL: 600`).

### 2. Graceful Partial Degradation (`COMPLETE` → `PARTIAL`)

Restart the simulators with Provider C forced into deterministic HTTP `503` failure mode (or `timeout` mode):

```bash
PROVIDER_C_MODE=always_503 uv run python providers_sim/run_providers.py
```

Querying `/api/v1/branches/BR-001/availability` now returns:
- HTTP `200 OK`
- `completeness_status: "PARTIAL"`
- Consolidated slots from healthy Providers A and B
- A structured entry in `warnings` identifying `provider-c`
- `X-Cache: MISS` and `X-Cache-TTL: 0` (partial responses are never pinned in the 45-second healthy cache)

After 3 consecutive failures, Provider C's independent circuit breaker opens (`CIRCUIT_OPEN`), failing fast with zero network I/O for 30 seconds before probing recovery in `HALF_OPEN`.

---

## Testing & Code Quality

```bash
# Run full unit + ASGI integration suite with branch coverage (>= 80% gate)
uv run pytest --cov=app --cov-report=term-missing --cov-fail-under=80

# Static linting
uv run ruff check .

# Formatting check
uv run ruff format --check .
```

---

## Documentation

- **OpenAPI 3.1 Contracts**: [`openapi/openapi.yaml`](openapi/openapi.yaml), [`openapi/provider-a.yaml`](openapi/provider-a.yaml), [`openapi/provider-b.yaml`](openapi/provider-b.yaml), [`openapi/provider-c.yaml`](openapi/provider-c.yaml)
- **Architectural Design & Evaluation Document (Spanish)**: [`docs/SOLUCION.md`](docs/SOLUCION.md)
