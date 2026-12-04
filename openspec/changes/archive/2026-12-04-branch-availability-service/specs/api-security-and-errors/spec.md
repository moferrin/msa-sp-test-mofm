# API Security and Errors Specification

## Purpose

Define Contract-First OpenAPI 3.1 governance under root `openapi/`, API key authentication, rate limiting, strict input validation, defensive security headers, and RFC 7807 `ProblemDetails` error handling.

## Requirements

### Requirement: Contract-First OpenAPI 3.1 Governance

The repository MUST maintain OpenAPI `3.1.0` contracts in root `openapi/`: `openapi/openapi.yaml` (public API) and provider contracts for Providers A, B, and C. All exposed routes, parameters, headers (`X-API-Key`, `X-Correlation-ID`, `X-Cache`, `X-Cache-TTL`, `X-Response-Time-Ms`), success payloads, and RFC 7807 error schemas MUST conform to `openapi/openapi.yaml`.

#### Scenario: Public API conforms to OpenAPI 3.1 contract

- GIVEN `openapi/openapi.yaml` declares OpenAPI `3.1.0` paths, headers, and schemas
- WHEN runtime routes and responses are checked against `openapi/openapi.yaml`
- THEN every endpoint, status code, header, and schema matches the contract

#### Scenario: Provider simulators conform to provider contracts

- GIVEN provider contracts exist in `openapi/` for Providers A, B, and C
- WHEN each simulator in `providers_sim/` serves requests
- THEN endpoints, media types, and payloads conform to its `openapi/` contract

### Requirement: API Key Authentication

All business endpoints MUST require a valid `X-API-Key` header verified with constant-time comparison against configured keys. Health probes (`/health/liveness`, `/health/readiness`) MAY bypass authentication. Missing or invalid keys MUST return HTTP `401` RFC 7807 `ProblemDetails` without leaking configured keys.

#### Scenario: Valid API key authorizes request

- GIVEN a configured API key
- WHEN a client sends a valid request with matching `X-API-Key`
- THEN the request is authenticated and processed

#### Scenario: Missing API key rejected

- GIVEN a protected business endpoint
- WHEN a client omits `X-API-Key`
- THEN the system returns HTTP `401` `application/problem+json`

#### Scenario: Invalid API key rejected without secret leakage

- GIVEN a request with `X-API-Key: wrong-key`
- WHEN the request hits a protected endpoint
- THEN the system returns HTTP `401` RFC 7807 `ProblemDetails`
- AND neither response nor logs expose configured API keys

### Requirement: Rate Limiting

The system MUST enforce configurable per-client rate limits (by API key or client IP) on business endpoints. Exceeding the quota SHALL return HTTP `429` with `Retry-After` and RFC 7807 `ProblemDetails`.

#### Scenario: Requests within quota succeed

- GIVEN a configured quota of `N` requests per window
- WHEN a client sends `<= N` requests within the window
- THEN all requests succeed normally

#### Scenario: Excess requests throttled with 429

- GIVEN a client has exhausted its current window quota
- WHEN an additional request arrives
- THEN the system returns HTTP `429` with `Retry-After` and `application/problem+json`

### Requirement: Input Validation and Defensive Security Headers

The system MUST strictly validate all path, query, and header inputs and reject invalid values with HTTP `422` RFC 7807 `ProblemDetails`. Every HTTP response MUST include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store`.

#### Scenario: Malformed query parameter rejected

- GIVEN an authenticated request with `date=2026-99-99`
- WHEN input validation executes
- THEN the system returns HTTP `422` `application/problem+json` naming the invalid `date` field

#### Scenario: Defensive security headers present on all responses

- GIVEN any request producing `200`, `4xx`, or `5xx`
- WHEN the response is returned
- THEN all mandatory defensive security headers are present

### Requirement: RFC 7807 ProblemDetails Error Format

All `4xx` and `5xx` responses MUST use `Content-Type: application/problem+json` with `type`, `title`, `status`, `detail`, `instance`, and `correlation_id` (plus `errors` on `422`). Unhandled exceptions MUST return sanitized HTTP `500` `ProblemDetails` with zero stack-trace leakage.

#### Scenario: Domain error serialized as RFC 7807

- GIVEN a request for a non-existent `branch_id`
- WHEN the error handler builds the `404` response
- THEN the `application/problem+json` body includes `type`, `title`, `status`, `detail`, `instance`, and `correlation_id`

#### Scenario: Unhandled exception sanitized as 500 ProblemDetails

- GIVEN an unexpected runtime error during request handling
- WHEN the global exception handler responds
- THEN the client receives sanitized HTTP `500` `application/problem+json` with `correlation_id` and no stack trace
