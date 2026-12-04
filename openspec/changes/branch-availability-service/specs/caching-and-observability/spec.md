# Caching and Observability Specification

## Purpose

Define differentiated-TTL Cache-Aside caching, per-key singleflight stampede prevention, diagnostic headers, structured JSON logging with correlation propagation, and health probes.

## Requirements

### Requirement: Differentiated-TTL Cache-Aside Strategy

The system MUST implement Cache-Aside with configurable TTLs defaulting to `600s` for branch directory responses and `45s` for `COMPLETE` availability responses. Cache keys MUST deterministically include all normalized query parameters. `PARTIAL` availability responses MUST NOT be cached with the full healthy TTL (bypass or shorter degraded TTL).

| Resource | Default TTL | Policy |
|---|---|---|
| Branch directory | `600s` | Cache by normalized filters |
| Availability (`COMPLETE`) | `45s` | Cache by `(branch_id, date, service_type)` |
| Availability (`PARTIAL`) | `0s` or `<= 10s` | Never full-TTL healthy cache |

#### Scenario: Availability cache MISS then HIT

- GIVEN an empty cache and healthy providers for `(BR-001, 2026-12-10, CREDITS)`
- WHEN two identical requests arrive within `45s`
- THEN the first returns `X-Cache: MISS`, `X-Cache-TTL: 45`
- AND the second returns `X-Cache: HIT` with zero upstream calls

#### Scenario: Branch directory uses 600s TTL

- GIVEN an empty cache
- WHEN a client queries `city=Quito` twice within `600s`
- THEN the first returns `X-Cache: MISS`, `X-Cache-TTL: 600` and the second returns `X-Cache: HIT`

#### Scenario: Expired cache entry refreshes

- GIVEN a cached availability entry whose `45s` TTL expired
- WHEN an identical query arrives
- THEN the system refreshes from providers and returns `X-Cache: MISS`

#### Scenario: Partial response does not poison healthy cache

- GIVEN Provider C fails, producing a `PARTIAL` response
- WHEN Provider C recovers and an identical query arrives
- THEN the caller is not pinned to a `45s` cached partial result

### Requirement: Singleflight Stampede Prevention

On concurrent misses for the same key, the system MUST coalesce execution via per-key singleflight locking so one upstream fetch runs while callers share the result. Distinct keys MUST execute concurrently.

#### Scenario: Concurrent misses coalesce into one fetch

- GIVEN an empty cache for `(BR-001, 2026-12-10, CREDITS)`
- WHEN 10 identical requests arrive concurrently
- THEN providers execute once and all 10 callers receive HTTP `200`

#### Scenario: Distinct keys do not block each other

- GIVEN an in-flight miss for `BR-001`
- WHEN a concurrent request arrives for `BR-002`
- THEN `BR-002` executes without waiting for `BR-001`

### Requirement: Diagnostic Headers and Cache Telemetry

Every business response MUST include `X-Cache` (`HIT`/`MISS`), `X-Cache-TTL`, `X-Response-Time-Ms`, and `X-Correlation-ID`. The cache SHOULD track hit, miss, and eviction counters.

#### Scenario: Diagnostic headers present on business responses

- GIVEN a valid authenticated business request
- WHEN the response returns
- THEN headers include `X-Cache`, `X-Cache-TTL`, `X-Response-Time-Ms`, and `X-Correlation-ID`

### Requirement: Structured JSON Logging and Correlation Propagation

All logs MUST be structured JSON with timestamp, level, event, and `correlation_id`, and MUST NOT log secrets (`X-API-Key`). Supplied `X-Correlation-ID` SHALL propagate to logs, outbound provider calls, and responses; missing IDs SHALL be generated as UUIDs.

#### Scenario: Caller correlation ID propagated end to end

- GIVEN a request with `X-Correlation-ID: corr-abc-123`
- WHEN processed across providers
- THEN JSON logs, outbound headers, and response header carry `corr-abc-123`

#### Scenario: Missing correlation ID auto-generated

- GIVEN a request without `X-Correlation-ID`
- WHEN processed
- THEN a generated UUID is logged and returned in `X-Correlation-ID`

### Requirement: Liveness and Readiness Health Probes

The system MUST expose unauthenticated `/health/liveness` (`200` when alive) and `/health/readiness` (reporting catalog, cache, and provider circuit states; `503` when unable to serve traffic).

#### Scenario: Liveness probe succeeds without API key

- GIVEN the service process is running
- WHEN a client calls `GET /health/liveness` without `X-API-Key`
- THEN the system returns HTTP `200` with status `"ok"`

#### Scenario: Readiness probe returns 503 when unready

- GIVEN all provider circuits are `OPEN` or critical dependencies are uninitialized
- WHEN a client calls `GET /health/readiness`
- THEN the system returns HTTP `503` with dependency status details
