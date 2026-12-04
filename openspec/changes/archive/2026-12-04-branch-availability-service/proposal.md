# Proposal: Branch Availability Service

## Intent

Deliver a BIAN-aligned microservice for Banco Pichincha querying commercial servicing availability (`ACCOUNT_OPENING`, `CREDITS`, `INVESTMENTS`) and enabled branches across three external providers with resilience, caching, and Contract-First OpenAPI 3.1 governance.

## Scope

### In Scope
- OpenAPI 3.1 contracts in `openapi/` (`openapi.yaml`, provider schemas).
- Hexagonal FastAPI service (`app/`, Python 3.12+, `uv`/`hatchling`): **Branch Location Operations** availability (`branch_id`, `date`, `service_type`) and **Branch Location Management / Location Data Management** branches (`city`, `province`, `region`, `service_type`).
- HTTP simulators (`providers_sim/`, `run_providers.py`): fast JSON (A), `defusedxml` XML (B), unstable JSON (C).
- Scatter-Gather, timeouts, `tenacity` retries, circuit breaker, `COMPLETE`/`PARTIAL` degradation.
- Cache-Aside (600s/45s TTLs), singleflight, stats, `X-Cache`/`X-Cache-TTL`/`X-Response-Time-Ms`, `structlog` JSON (`X-Correlation-ID`), `/health/{liveness,readiness}`.
- Pydantic v2 validation, `X-API-Key`, rate limiting, security headers, RFC 7807 `ProblemDetails`.
- `pytest` (>=80%), `README.md`, Spanish `docs/SOLUCION.md` (7 questions).

### Out of Scope
- Booking mutations, CRM/identity integration, external Redis/PostgreSQL/OAuth2 (v2).

## Capabilities

### New Capabilities
- `availability-query`: Branch availability via Scatter-Gather and partial degradation.
- `branch-directory`: Enabled branch lookup by city, province, region, service type.
- `provider-integration-resilience`: Three HTTP simulators (JSON, `defusedxml` XML, unstable JSON) with timeouts, retries, circuit breakers.
- `caching-and-observability`: Differentiated-TTL Cache-Aside, singleflight, headers, JSON logs, health probes.
- `api-security-and-errors`: OpenAPI 3.1 contracts, validation, `X-API-Key`, rate limiting, security headers, RFC 7807.

### Modified Capabilities
- None

## Approach

Pair Contract-First OpenAPI 3.1 (`openapi/`) with Hexagonal Architecture (`app/`): stdlib `domain/`, `Protocol` ports/services in `application/`, FastAPI/HTTP/XML/cache/repo adapters in `infrastructure/`, verified via `providers_sim/`.

## Affected Areas

| Area | Impact | Description |
|---|---|---|
| `openapi/` | New | OpenAPI 3.1 `openapi.yaml`, provider schemas |
| `pyproject.toml`, `.env.example` | New | `uv`/`hatchling`, deps, pytest/ruff |
| `app/domain/`, `app/application/` | New | Stdlib models, protocols, services |
| `app/infrastructure/` | New | FastAPI, auth, RFC 7807, providers, cache, repo |
| `providers_sim/` | New | 3 HTTP simulators, `run_providers.py` |
| `tests/`, `README.md`, `docs/SOLUCION.md` | New | Tests, guide, Spanish architecture doc |

## Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| Provider C faults | High | Timeouts, retries, circuit breaker, `PARTIAL` |
| Provider B XXE | Med | `defusedxml` parsing |
| Cache stampede | Med | Per-key `asyncio.Lock` |
| Domain coupling | Low | Stdlib-only `app/domain/` |

## Rollback Plan

Greenfield repo: revert commits or delete `openapi/`, `pyproject.toml`, `app/`, `providers_sim/`, `tests/`, `README.md`, `docs/SOLUCION.md`.

## Dependencies

Python 3.12+, `uv`, `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `httpx`, `tenacity`, `structlog`, `defusedxml`, `pytest`, `pytest-asyncio`, `pytest-cov`, `ruff`.

## Success Criteria

- [ ] `openapi/` contracts match FastAPI routes and RFC 7807.
- [ ] `providers_sim/run_providers.py` serves 3 providers; service aggregates and degrades (`PARTIAL`).
- [ ] Cache-Aside enforces 600s/45s TTLs, `X-Cache`/`X-Cache-TTL`, singleflight.
- [ ] `uv run pytest --cov=app` (>=80%), `uv run ruff check .`, docs complete.
