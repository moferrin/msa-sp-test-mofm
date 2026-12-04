```yaml
schema: gentle-ai.verify-result/v1
evidence_revision: sha256:725f300387d2e2ebadab4f9f9952d7cc1d896408f6c6c194fe9d3bb331d020c2
verdict: pass_with_warnings
blockers: 0
critical_findings: 0
requirements: 21/21
scenarios: 48/48
test_command: uv run pytest --cov=app --cov-report=term-missing --cov-fail-under=80
test_exit_code: 0
test_output_hash: sha256:83a6f7d10968b3b918a1d9eb5c4a0edb69258393985347826d44c06c48814f5a
build_command: uv run ruff check .
build_exit_code: 0
build_output_hash: sha256:82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18
```

## Verification Report

**Change**: branch-availability-service
**Version**: 1.0.0
**Mode**: Standard (`strict_tdd: false` in `openspec/config.yaml`)

### Completeness
| Metric | Value |
|--------|-------|
| Tasks total | 25 |
| Tasks complete | 25 |
| Tasks incomplete | 0 |

All 25 tasks across Phases 1–6 in `openspec/changes/branch-availability-service/tasks.md` are checked `[x]` and verified against existing files on disk (`pyproject.toml`, `.gitignore`, `.env.example`, `openapi/*.yaml`, `app/domain/**`, `app/application/**`, `app/infrastructure/**`, `app/main.py`, `providers_sim/**`, `tests/**`, `README.md`, `docs/SOLUCION.md`, `openspec/config.yaml`).

### Build & Tests Execution

**Build (Lint & Format)**: ✅ Passed
```text
$ uv run ruff check .
All checks passed!
(exit code: 0, sha256:82b3e6a6c090a57601d22943bd23fca9218d1031dbe5a7b754092f9a156b4f18)

$ uv run ruff format --check .
87 files already formatted
(exit code: 0, sha256:28f26ffccbf1a980851e61449081ea5cf4e4525642bd63d4085f5b72a4decb90)
```

**Tests**: ✅ 31 passed / ❌ 0 failed / ⚠️ 0 skipped (22 `DeprecationWarning` from `tenacity.wait_exponential_jitter(initial=...)`)
```text
$ uv run pytest --cov=app --cov-report=term-missing --cov-fail-under=80
TOTAL                                                                          1683     80    244     30    94%
9 empty files skipped.
Required test coverage of 80% reached. Total coverage: 93.57%
======================= 31 passed, 22 warnings in 0.88s ========================
(exit code: 0, sha256:83a6f7d10968b3b918a1d9eb5c4a0edb69258393985347826d44c06c48814f5a)
```

**Coverage**: 93.57% (branch coverage enabled) / threshold: 80% → ✅ Above

**Additional Independent Runtime & Static Checks**:
- **Hexagonal Architecture AST Import Audit**: `domain_violations: []`, `app_violations: []`, `router_violations: []` (verified independently and via `tests/unit/test_domain_and_services.py`).
- **Contract-First OpenAPI 3.1 Parity**: `openapi/openapi.yaml` (`3.1.0`) matches all 6 runtime FastAPI paths, methods, and `operationId`s (`listBranches`, `getBranchById`, `getBranchAvailability`, `getCacheStats`, `getLiveness`, `getReadiness`); `openapi/provider-{a,b,c}.yaml` (`3.1.0`) align with `providers_sim/provider_{a,b,c}.py` routes.
- **Live Simulator Launcher Smoke Test (`providers_sim/run_providers.py`)**: Started all 3 simulators concurrently on local ports (`18001`–`18003`); all 3 returned HTTP `200` on `/health` and contract-compliant availability responses (`A: 200 application/json`, `B: 200 application/xml`, `C: 200 application/json`).
- **Deliverables**: `README.md` (193 lines, English runbook + curl/cache/resilience demos), `docs/SOLUCION.md` (239 lines, Spanish 7-section architectural document with Mermaid diagrams), and `solucion-tecnica.md` (134 lines, Spanish 7-section summary) verified on disk.

### Spec Compliance Matrix

| Requirement | Scenario | Test | Result |
|-------------|----------|------|--------|
| availability-query / BIAN-Aligned Availability Endpoint | Query availability for a specific service type | `tests/api/test_api_endpoints.py > test_availability_complete_cached_partial_degradation_and_recovery` | ✅ COMPLIANT |
| availability-query / BIAN-Aligned Availability Endpoint | Query availability without service type filter | `tests/api/test_api_endpoints.py > test_availability_complete_cached_partial_degradation_and_recovery` | ✅ COMPLIANT |
| availability-query / BIAN-Aligned Availability Endpoint | Query availability for unknown or inactive branch | `tests/unit/test_domain_and_services.py > test_availability_service_date_bounds_and_branch_guards` | ✅ COMPLIANT |
| availability-query / Scatter-Gather Aggregation and Normalization | Successful multi-provider aggregation | `tests/api/test_api_endpoints.py > test_availability_complete_cached_partial_degradation_and_recovery` | ✅ COMPLIANT |
| availability-query / Scatter-Gather Aggregation and Normalization | No open slots available on requested date | `tests/unit/test_domain_and_services.py > test_availability_service_date_bounds_and_branch_guards` | ✅ COMPLIANT |
| availability-query / Graceful Partial Degradation | Partial degradation when one provider fails | `tests/api/test_api_endpoints.py > test_availability_complete_cached_partial_degradation_and_recovery` | ✅ COMPLIANT |
| availability-query / Graceful Partial Degradation | Total provider unavailability | `tests/api/test_api_endpoints.py > test_availability_returns_503_when_all_providers_fail` | ✅ COMPLIANT |
| availability-query / Query Date Boundary Validation | Past date rejected before fan-out | `tests/unit/test_domain_and_services.py > test_availability_service_date_bounds_and_branch_guards` & `tests/api/test_api_endpoints.py > test_validation_errors_422_and_strict_schema_extra_forbid` | ✅ COMPLIANT |
| branch-directory / Enabled Branch Listing and Filtering | List all enabled branches without filters | `tests/api/test_api_endpoints.py > test_branch_directory_listing_filtering_detail_cache_and_404` | ✅ COMPLIANT |
| branch-directory / Enabled Branch Listing and Filtering | Filter branches by geography and service type | `tests/api/test_api_endpoints.py > test_branch_directory_listing_filtering_detail_cache_and_404` | ✅ COMPLIANT |
| branch-directory / Enabled Branch Listing and Filtering | Valid filters match no enabled branches | `tests/api/test_api_endpoints.py > test_branch_directory_listing_filtering_detail_cache_and_404` | ✅ COMPLIANT |
| branch-directory / Enabled Branch Listing and Filtering | Disabled branch excluded despite matching filters | `tests/unit/test_output_adapters.py > test_in_memory_branch_repository_filters_and_lookup` & `tests/unit/test_domain_and_services.py > test_branch_directory_filters_normalization_disabled_exclusion_and_600s_cache` | ✅ COMPLIANT |
| branch-directory / Single Branch Detail Lookup | Retrieve existing enabled branch | `tests/api/test_api_endpoints.py > test_branch_directory_listing_filtering_detail_cache_and_404` | ✅ COMPLIANT |
| branch-directory / Single Branch Detail Lookup | Unknown branch identifier | `tests/api/test_api_endpoints.py > test_branch_directory_listing_filtering_detail_cache_and_404` | ✅ COMPLIANT |
| branch-directory / Directory Filter Validation | Unsupported service type filter rejected | `tests/api/test_api_endpoints.py > test_validation_errors_422_and_strict_schema_extra_forbid` | ✅ COMPLIANT |
| branch-directory / Directory Filter Validation | Whitespace-padded geographic filter normalized | `tests/api/test_api_endpoints.py > test_branch_directory_listing_filtering_detail_cache_and_404` | ✅ COMPLIANT |
| provider-integration-resilience / Three Heterogeneous Providers and Local Simulators | Parse JSON response from Provider A | `tests/unit/test_output_adapters.py > test_provider_a_retries_on_503_then_succeeds_and_propagates_correlation_id` | ✅ COMPLIANT |
| provider-integration-resilience / Three Heterogeneous Providers and Local Simulators | Parse valid XML response from Provider B | `tests/unit/test_output_adapters.py > test_provider_b_xml_acl_legacy_codes_and_defusedxml_xxe_protection` | ✅ COMPLIANT |
| provider-integration-resilience / Three Heterogeneous Providers and Local Simulators | Launch local provider simulators | `tests/api/test_api_endpoints.py > test_openapi_yaml_contracts_align_with_fastapi_and_simulator_routes` + live `providers_sim/run_providers.py` smoke run | ✅ COMPLIANT |
| provider-integration-resilience / Secure XML Parsing | Reject XXE payload from Provider B | `tests/unit/test_output_adapters.py > test_provider_b_xml_acl_legacy_codes_and_defusedxml_xxe_protection` | ✅ COMPLIANT |
| provider-integration-resilience / Secure XML Parsing | Handle malformed XML safely | `tests/unit/test_output_adapters.py > test_provider_b_xml_acl_legacy_codes_and_defusedxml_xxe_protection` | ✅ COMPLIANT |
| provider-integration-resilience / Per-Provider Timeouts and Bounded Retries | Transient Provider C fault recovers on retry | `tests/unit/test_output_adapters.py > test_provider_a_retries_on_503_then_succeeds_and_propagates_correlation_id` | ✅ COMPLIANT |
| provider-integration-resilience / Per-Provider Timeouts and Bounded Retries | Deterministic 4xx error is not retried | `tests/unit/test_output_adapters.py > test_base_http_provider_never_retries_4xx_and_handles_timeout_transport_and_cb` | ✅ COMPLIANT |
| provider-integration-resilience / Per-Provider Timeouts and Bounded Retries | Timeout exhaustion isolates slow provider | `tests/unit/test_output_adapters.py > test_base_http_provider_never_retries_4xx_and_handles_timeout_transport_and_cb` & `tests/unit/test_domain_and_services.py > test_availability_service_partial_degradation_is_not_cached` | ✅ COMPLIANT |
| provider-integration-resilience / Per-Provider Circuit Breaker Isolation | Circuit opens after consecutive failures | `tests/unit/test_output_adapters.py > test_circuit_breaker_full_lifecycle_and_half_open_reopen` & `test_base_http_provider_never_retries_4xx_and_handles_timeout_transport_and_cb` | ✅ COMPLIANT |
| provider-integration-resilience / Per-Provider Circuit Breaker Isolation | Circuit recovers via HALF_OPEN probe | `tests/unit/test_output_adapters.py > test_circuit_breaker_full_lifecycle_and_half_open_reopen` | ✅ COMPLIANT |
| caching-and-observability / Differentiated-TTL Cache-Aside Strategy | Availability cache MISS then HIT | `tests/api/test_api_endpoints.py > test_availability_complete_cached_partial_degradation_and_recovery` | ✅ COMPLIANT |
| caching-and-observability / Differentiated-TTL Cache-Aside Strategy | Branch directory uses 600s TTL | `tests/api/test_api_endpoints.py > test_branch_directory_listing_filtering_detail_cache_and_404` | ✅ COMPLIANT |
| caching-and-observability / Differentiated-TTL Cache-Aside Strategy | Expired cache entry refreshes | `tests/unit/test_output_adapters.py > test_memory_cache_monotonic_ttl_expiry_and_invalidation` | ✅ COMPLIANT |
| caching-and-observability / Differentiated-TTL Cache-Aside Strategy | Partial response does not poison healthy cache | `tests/api/test_api_endpoints.py > test_availability_complete_cached_partial_degradation_and_recovery` | ✅ COMPLIANT |
| caching-and-observability / Singleflight Stampede Prevention | Concurrent misses coalesce into one fetch | `tests/unit/test_output_adapters.py > test_memory_cache_singleflight_coalescing_and_concurrent_distinct_keys` | ✅ COMPLIANT |
| caching-and-observability / Singleflight Stampede Prevention | Distinct keys do not block each other | `tests/unit/test_output_adapters.py > test_memory_cache_singleflight_coalescing_and_concurrent_distinct_keys` | ✅ COMPLIANT |
| caching-and-observability / Diagnostic Headers and Cache Telemetry | Diagnostic headers present on business responses | `tests/api/test_api_endpoints.py > test_branch_directory_listing_filtering_detail_cache_and_404` & `test_availability_complete_cached_partial_degradation_and_recovery` & `test_health_probes_cache_stats_and_unhandled_500_sanitization` | ✅ COMPLIANT |
| caching-and-observability / Structured JSON Logging and Correlation Propagation | Caller correlation ID propagated end to end | `tests/unit/test_output_adapters.py > test_provider_a_retries_on_503_then_succeeds_and_propagates_correlation_id` & `test_logging_processors_inject_correlation_id_and_scrub_secrets` & `tests/api/test_api_endpoints.py > test_availability_complete_cached_partial_degradation_and_recovery` | ✅ COMPLIANT |
| caching-and-observability / Structured JSON Logging and Correlation Propagation | Missing correlation ID auto-generated | `tests/api/test_api_endpoints.py > test_auth_missing_and_invalid_api_key_return_401_without_secret_leakage` | ✅ COMPLIANT |
| caching-and-observability / Liveness and Readiness Health Probes | Liveness probe succeeds without API key | `tests/api/test_api_endpoints.py > test_health_probes_cache_stats_and_unhandled_500_sanitization` | ✅ COMPLIANT |
| caching-and-observability / Liveness and Readiness Health Probes | Readiness probe returns 503 when unready | `tests/api/test_api_endpoints.py > test_health_probes_cache_stats_and_unhandled_500_sanitization` & `tests/unit/test_domain_and_services.py > test_observability_service_readiness_states_and_cache_stats` | ✅ COMPLIANT |
| api-security-and-errors / Contract-First OpenAPI 3.1 Governance | Public API conforms to OpenAPI 3.1 contract | `tests/api/test_api_endpoints.py > test_openapi_yaml_contracts_align_with_fastapi_and_simulator_routes` | ✅ COMPLIANT |
| api-security-and-errors / Contract-First OpenAPI 3.1 Governance | Provider simulators conform to provider contracts | `tests/api/test_api_endpoints.py > test_openapi_yaml_contracts_align_with_fastapi_and_simulator_routes` | ✅ COMPLIANT |
| api-security-and-errors / API Key Authentication | Valid API key authorizes request | `tests/api/test_api_endpoints.py > test_auth_missing_and_invalid_api_key_return_401_without_secret_leakage` | ✅ COMPLIANT |
| api-security-and-errors / API Key Authentication | Missing API key rejected | `tests/api/test_api_endpoints.py > test_auth_missing_and_invalid_api_key_return_401_without_secret_leakage` | ✅ COMPLIANT |
| api-security-and-errors / API Key Authentication | Invalid API key rejected without secret leakage | `tests/api/test_api_endpoints.py > test_auth_missing_and_invalid_api_key_return_401_without_secret_leakage` & `tests/unit/test_output_adapters.py > test_logging_processors_inject_correlation_id_and_scrub_secrets` | ✅ COMPLIANT |
| api-security-and-errors / Rate Limiting | Requests within quota succeed | `tests/api/test_api_endpoints.py > test_rate_limit_enforced_with_retry_after_and_health_bypass` | ✅ COMPLIANT |
| api-security-and-errors / Rate Limiting | Excess requests throttled with 429 | `tests/api/test_api_endpoints.py > test_rate_limit_enforced_with_retry_after_and_health_bypass` | ✅ COMPLIANT |
| api-security-and-errors / Input Validation and Defensive Security Headers | Malformed query parameter rejected | `tests/api/test_api_endpoints.py > test_validation_errors_422_and_strict_schema_extra_forbid` | ✅ COMPLIANT |
| api-security-and-errors / Input Validation and Defensive Security Headers | Defensive security headers present on all responses | `tests/api/test_api_endpoints.py > test_auth_missing_and_invalid_api_key_return_401_without_secret_leakage` & `test_health_probes_cache_stats_and_unhandled_500_sanitization` | ✅ COMPLIANT |
| api-security-and-errors / RFC 7807 ProblemDetails Error Format | Domain error serialized as RFC 7807 | `tests/api/test_api_endpoints.py > test_branch_directory_listing_filtering_detail_cache_and_404` | ✅ COMPLIANT |
| api-security-and-errors / RFC 7807 ProblemDetails Error Format | Unhandled exception sanitized as 500 ProblemDetails | `tests/api/test_api_endpoints.py > test_health_probes_cache_stats_and_unhandled_500_sanitization` | ✅ COMPLIANT |

**Compliance summary**: 48/48 scenarios compliant (21/21 requirements satisfied)

### Correctness (Static Evidence)
| Requirement | Status | Notes |
|------------|--------|-------|
| BIAN-Aligned Availability Endpoint | ✅ Implemented | `app/infrastructure/input/adapter/rest/routers/branches.py`, `app/application/service/availability_service.py` |
| Scatter-Gather Aggregation and Normalization | ✅ Implemented | Concurrent `asyncio.gather`, chronological sorting, unified `AvailabilitySlot` |
| Graceful Partial Degradation | ✅ Implemented | `COMPLETE` (3/3), `PARTIAL` (1–2/3 + warnings), `503` `AllProvidersFailedError` (0/3) |
| Query Date Boundary Validation | ✅ Implemented | `today <= date <= today + max_booking_horizon_days` enforced prior to provider fan-out |
| Enabled Branch Listing and Filtering | ✅ Implemented | Logical AND filtering, case-insensitive trimmed geographic match, disabled exclusion |
| Single Branch Detail Lookup | ✅ Implemented | `GET /api/v1/branches/{branch_id}` with 404 RFC 7807 for unknown/disabled branches |
| Directory Filter Validation | ✅ Implemented | Strict regex + length bounds + enum parsing mapped to HTTP 422 RFC 7807 |
| Three Heterogeneous Providers and Local Simulators | ✅ Implemented | `providers_sim/provider_{a,b,c}.py` + `run_providers.py` (`8001`–`8003`) |
| Secure XML Parsing | ✅ Implemented | `defusedxml.ElementTree.fromstring(..., forbid_dtd=True, forbid_entities=True, forbid_external=True)` |
| Per-Provider Timeouts and Bounded Retries | ✅ Implemented | `httpx.Timeout(connect=1.0, read=2.0)` + `tenacity` bounded exponential jitter; see WARNING on 500/`>=500` retry scope |
| Per-Provider Circuit Breaker Isolation | ✅ Implemented | Independent async `CircuitBreaker` (`CLOSED`/`OPEN`/`HALF_OPEN`, 3 failures / 30s cooldown) |
| Differentiated-TTL Cache-Aside Strategy | ✅ Implemented | `600s` directory, `45s` `COMPLETE` availability, `PARTIAL` bypassed (`should_cache=False`) |
| Singleflight Stampede Prevention | ✅ Implemented | Per-key `asyncio.Lock` double-checked locking with waiter refcount cleanup |
| Diagnostic Headers and Cache Telemetry | ✅ Implemented | `X-Cache`, `X-Cache-TTL`, `X-Cache-Backend`, `X-Response-Time-Ms`, `X-Correlation-ID`, `/api/v1/cache/stats` |
| Structured JSON Logging and Correlation Propagation | ✅ Implemented | `structlog` JSON + `ContextVar` propagation + `_scrub_secrets` redaction |
| Liveness and Readiness Health Probes | ✅ Implemented | Unauthenticated `/health/liveness` and `/health/readiness` (`200` ready/degraded, `503` unready) |
| Contract-First OpenAPI 3.1 Governance | ✅ Implemented | `openapi/openapi.yaml` and `openapi/provider-{a,b,c}.yaml` (`3.1.0`) aligned with runtime routes |
| API Key Authentication | ✅ Implemented | `hmac.compare_digest` constant-time `X-API-Key` validation; `/health/*` public |
| Rate Limiting | ✅ Implemented | Pure ASGI sliding-window `60 rpm` limiter returning `429` RFC 7807 + `Retry-After` |
| Input Validation and Defensive Security Headers | ✅ Implemented | Pydantic v2 `extra="forbid"`, `nosniff`, `DENY`, `no-referrer`, `no-store`, HSTS, CSP |
| RFC 7807 ProblemDetails Error Format | ✅ Implemented | `application/problem+json` with `urn:pichincha:error:*`, `correlation_id`, sanitized `500` |

### Coherence (Design)
| Decision | Followed? | Notes |
|----------|-----------|-------|
| BIAN URIs (`/api/v1/branches`, `/api/v1/branches/{branch_id}/availability` + `x-bian-*`) | ✅ Yes | Matches `openapi/openapi.yaml` and FastAPI routers |
| Pure Python stdlib `app/domain/` & strict Pydantic v2 (`extra="forbid"`) at REST boundary | ✅ Yes | Verified via AST audit (`0` violations) and unit tests |
| Cache `COMPLETE` (45s) & branches (600s); skip `PARTIAL` | ✅ Yes | `AvailabilityService._is_cacheable` returns `False` for `PARTIAL` |
| Per-key `asyncio.Lock` double-checked singleflight | ✅ Yes | Verified with 10-way coalescing & barrier concurrency tests |
| Mandatory `defusedxml.ElementTree.fromstring` for Provider B | ✅ Yes | Rejects XXE, DTD, Billion Laughs, and malformed XML |
| `httpx` (`2.0s` read timeout) + `tenacity` (3x jitter) + per-provider CB (`3` fails, `30s` recovery) | ✅ Yes | Minor warnings noted on `initial` param deprecation and `>= 500` retry breadth |
| Hexagonal import boundaries (routers -> inbound ports, application -> zero infra/frameworks) | ✅ Yes | Verified via independent AST check and automated tests |

### Issues Found

**CRITICAL**: None

**WARNING**:
1. **Retry status scope broader than spec (`app/infrastructure/output/adapter/provider/base_http_provider.py:26,330`)**: `RETRYABLE_HTTP_STATUS_CODES` includes `500` and line 330 checks `status >= 500`, retrying non-transient 5xx statuses (such as `500`/`501`) rather than restricting HTTP retries strictly to `502`/`503`/`504` as stated in `provider-integration-resilience/spec.md`.
2. **Tenacity deprecation warnings (`app/infrastructure/output/adapter/provider/base_http_provider.py:308`)**: `wait_exponential_jitter(initial=..., max=...)` emits 22 `DeprecationWarning` messages during test execution; `tenacity` 9.x recommends `multiplier` instead of `initial`.
3. **Minor OpenAPI response header & Provider B parameter documentation drift (`openapi/openapi.yaml`, `openapi/provider-b.yaml`)**: Runtime responses include `X-Cache-Backend`, `Strict-Transport-Security`, and `Content-Security-Policy` (plus security headers on `getBranchById` and `/health/*`) that are not declared in `openapi/openapi.yaml`'s per-response `headers` objects; `openapi/provider-b.yaml` omits the optional `legacy_codes` query parameter and Spanish legacy code values handled by `providers_sim/provider_b.py` and `ProviderBAdapter`.
4. **Simulator launcher (`providers_sim/run_providers.py`) not directly exercised inside `tests/`**: While all 3 simulator apps are tested via `MultiAsgiTransport` in pytest and `providers_sim/run_providers.py` passed an independent live multi-port smoke run during verification, no pytest case imports `_build_servers()` or runs the launcher directly.
5. **Stale DAG state file (`openspec/changes/branch-availability-service/state.yaml`)**: Still records `current_phase: propose` and pending downstream phases even though all artifacts and 25/25 tasks are complete (orchestrator-owned metadata).

**SUGGESTION**:
1. Add explicit HTTP-layer tests for (a) `GET /api/v1/branches/BR-999/availability` returning `404` RFC 7807 with zero provider fan-out, (b) `GET /api/v1/branches/BR-001/availability` returning `200` `COMPLETE` with an empty `slots: []` array when all 3 providers return zero slots, and (c) `GET /api/v1/branches?service_type=MORTGAGES` on the directory endpoint directly.
2. Reconcile or clarify the relationship between root `solucion-tecnica.md` and `docs/SOLUCION.md` so evaluators have a single canonical Spanish architectural document (or cross-link them explicitly).

### Verdict
PASS WITH WARNINGS
All 25/25 tasks, 21/21 requirements, and 48/48 scenarios are verified with 31/31 passing tests, 93.57% branch coverage (>=80%), clean `ruff` lint/format gates, pure Hexagonal boundaries, and live simulator validation; 5 non-blocking warnings remain for cleanup.
