# Tasks: Branch Availability Service

## Review Workload Forecast

|Field|Value|
|---|---|
|Estimated changed lines|~1800-2400|
|400-line budget risk|High|
|Chained PRs recommended|Yes|
|Suggested split|PR 1 -> PR 2 -> PR 3 -> PR 4|
|Delivery strategy|ask-on-risk|
|Chain strategy|pending|

Decision needed before apply: Yes
Chained PRs recommended: Yes
Chain strategy: pending
400-line budget risk: High

### Suggested Work Units

|Unit|Goal|Likely PR|Focused test command|Runtime harness|Rollback boundary|
|---|---|---|---|---|---|
|1|Scaffolding, OpenAPI 3.1, Domain, Application|PR 1|`uv run pytest tests/unit/test_domain_and_services.py`|N/A (pure stdlib/contracts)|`pyproject.toml`, `openapi/`, `app/domain/`, `app/application/`|
|2|Simulators, output adapters, config|PR 2|`uv run pytest tests/unit/test_output_adapters.py`|`uv run python providers_sim/run_providers.py`|`providers_sim/`, `app/infrastructure/output/`, `app/infrastructure/config/`|
|3|REST input adapters, security, RFC 7807, `app/main.py`|PR 3|`uv run pytest tests/api/`|`uv run uvicorn app.main:app --port 8000`|`app/infrastructure/input/`, `app/infrastructure/exception/`, `app/main.py`|
|4|Tests (`>=80%`), docs, OpenSpec config|PR 4|`uv run pytest --cov=app --cov-fail-under=80 && uv run ruff check .`|Live smoke on `localhost:8000` + simulators|`tests/`, `README.md`, `docs/SOLUCION.md`, `openspec/config.yaml`|

## Phase 1: Project Scaffolding & Contract-First OpenAPI 3.1

- [ ] 1.1 Create `pyproject.toml`, `.gitignore`, `.env.example` (`uv`/`hatchling`, `packages = ["app"]`, deps, pytest, ruff).
- [ ] 1.2 Create `openapi/openapi.yaml` (OpenAPI 3.1): BIAN routes, `X-API-Key`, diagnostic headers, RFC 7807 `ProblemDetails`.
- [ ] 1.3 Create `openapi/provider-a.yaml`, `openapi/provider-b.yaml`, `openapi/provider-c.yaml` (JSON, XML, unstable JSON contracts).

## Phase 2: Pure Domain Layer

- [ ] 2.1 Create stdlib enums: `app/domain/type/service_type.py`, `app/domain/type/availability_status.py`, `app/domain/type/region.py`.
- [ ] 2.2 Create frozen stdlib models: `app/domain/model/branch.py`, `app/domain/model/availability.py`, `app/domain/model/cache.py`, `app/domain/model/query_result.py`.
- [ ] 2.3 Create domain/integration exceptions in `app/domain/exception/errors.py`.

## Phase 3: Application Layer

- [ ] 3.1 Create inbound `Protocol`s: `app/application/port/input/availability_use_case.py`, `app/application/port/input/branch_directory_use_case.py`, `app/application/port/input/health_use_case.py`.
- [ ] 3.2 Create outbound `Protocol`s: `app/application/port/output/branch_repository.py`, `app/application/port/output/availability_provider.py`, `app/application/port/output/cache_port.py`.
- [ ] 3.3 Implement Scatter-Gather, 45s `COMPLETE`-only cache, `COMPLETE`/`PARTIAL`/503 in `app/application/service/availability_service.py`.
- [ ] 3.4 Implement 600s directory filtering/lookup in `app/application/service/branch_directory_service.py` and health/stats in `app/application/service/observability_service.py`.

## Phase 4: Infrastructure Output Adapters & Simulators

- [ ] 4.1 Create simulators (`8001`-`8003`) and launcher: `providers_sim/provider_a.py`, `providers_sim/provider_b.py`, `providers_sim/provider_c.py`, `providers_sim/run_providers.py`.
- [ ] 4.2 Implement Ecuador branch catalog in `app/infrastructure/output/adapter/repository/in_memory_branch_repository.py`.
- [ ] 4.3 Implement monotonic TTL cache, per-key `asyncio.Lock` singleflight, stats in `app/infrastructure/output/adapter/cache/memory_cache.py`.
- [ ] 4.4 Implement async circuit breaker and `httpx`/`tenacity` client in `app/infrastructure/output/adapter/provider/circuit_breaker.py`, `app/infrastructure/output/adapter/provider/base_http_provider.py`.
- [ ] 4.5 Implement adapters (JSON, `defusedxml` XXE-safe XML, unstable JSON): `app/infrastructure/output/adapter/provider/provider_a_adapter.py`, `app/infrastructure/output/adapter/provider/provider_b_adapter.py`, `app/infrastructure/output/adapter/provider/provider_c_adapter.py`.
- [ ] 4.6 Implement settings, secret-safe `structlog` JSON, DI container: `app/infrastructure/config/settings.py`, `app/infrastructure/config/logging.py`, `app/infrastructure/config/container.py`.

## Phase 5: Infrastructure Input Adapters & App Wiring

- [ ] 5.1 Implement RFC 7807 handlers (401/404/422/429/500/503 + `correlation_id`) in `app/infrastructure/exception/handlers.py`.
- [ ] 5.2 Implement constant-time `X-API-Key` auth in `app/infrastructure/input/adapter/rest/security.py`.
- [ ] 5.3 Implement correlation/timing, 60-rpm rate limiter, security headers: `app/infrastructure/input/adapter/rest/middlewares/correlation.py`, `app/infrastructure/input/adapter/rest/middlewares/rate_limit.py`, `app/infrastructure/input/adapter/rest/middlewares/security_headers.py`.
- [ ] 5.4 Implement strict Pydantic v2 schemas (`extra="forbid"`): `app/infrastructure/input/adapter/rest/schemas/common.py`, `app/infrastructure/input/adapter/rest/schemas/branch.py`, `app/infrastructure/input/adapter/rest/schemas/availability.py`.
- [ ] 5.5 Implement BIAN/health/stats routers and FastAPI lifespan wiring: `app/infrastructure/input/adapter/rest/routers/branches.py`, `app/infrastructure/input/adapter/rest/routers/health.py`, `app/main.py`.

## Phase 6: Automated Tests, Documentation & Evaluation Deliverables

- [ ] 6.1 Unit tests (`tests/unit/test_domain_and_services.py`, `tests/unit/test_output_adapters.py`): Scatter-Gather (`COMPLETE`/`PARTIAL`/503), filters, TTL/singleflight, CB, retries/no-4xx, `defusedxml` XXE.
- [ ] 6.2 ASGI API tests (`tests/api/test_api_endpoints.py`): `X-API-Key` 401, 429, headers, RFC 7807 404/422/503, `X-Cache`/`X-Cache-TTL`, health probes, simulators (`>=80%` cov).
- [ ] 6.3 Write English runbook `README.md` and Spanish 7-question evaluation doc `docs/SOLUCION.md`.
- [ ] 6.4 Update `openspec/config.yaml` testing config once `uv run pytest` is verified.
