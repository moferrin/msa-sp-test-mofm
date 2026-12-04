# Provider Integration and Resilience Specification

## Purpose

Define heterogeneous provider contracts, runnable local HTTP simulators (`providers_sim/`), XXE-safe XML parsing, per-provider timeouts, bounded retries, and circuit breaker isolation.

## Requirements

### Requirement: Three Heterogeneous Providers and Local Simulators

The system SHALL integrate with three independent HTTP availability providers backed by runnable local simulators in `providers_sim/` and documented by wire contracts in `openapi/`.

| Provider | Wire Format | Profile |
|---|---|---|
| Provider A | JSON | Fast, stable low-latency provider |
| Provider B | XML | Structured XML availability document provider |
| Provider C | JSON | Unstable provider with latency spikes and transient 5xx faults |

#### Scenario: Parse JSON response from Provider A

- GIVEN Provider A simulator returns HTTP `200` with valid JSON slots
- WHEN the Provider A adapter processes the payload
- THEN slots map into normalized domain entities attributed to Provider A

#### Scenario: Parse valid XML response from Provider B

- GIVEN Provider B simulator returns HTTP `200` with a valid XML slot document
- WHEN the Provider B adapter parses the payload
- THEN slots map into normalized domain entities attributed to Provider B

#### Scenario: Launch local provider simulators

- GIVEN workspace dependencies are installed
- WHEN an operator runs the launcher under `providers_sim/`
- THEN Providers A, B, and C listen on configured local ports serving contract-compliant payloads

### Requirement: Secure XML Parsing

The system MUST parse Provider B XML using XXE-safe defenses forbidding DTD declarations, external entities, and entity expansion attacks. Malformed or malicious XML MUST fail cleanly as a Provider B fault without crashing or leaking parser internals.

#### Scenario: Reject XXE payload from Provider B

- GIVEN Provider B returns XML containing `<!DOCTYPE>` and an external `<!ENTITY>`
- WHEN the Provider B adapter parses the response
- THEN entity resolution is blocked and a handled provider fault is recorded
- AND availability queries degrade to `PARTIAL` using Providers A and C

#### Scenario: Handle malformed XML safely

- GIVEN Provider B returns truncated or invalid XML
- WHEN the Provider B adapter parses the response
- THEN the fault is captured and logged with zero unhandled exceptions

### Requirement: Per-Provider Timeouts and Bounded Retries

The system MUST enforce configurable per-provider connect and read timeouts. It SHALL retry only transient transport errors, timeouts, and HTTP `502`/`503`/`504` using bounded exponential backoff with jitter, and MUST NOT retry HTTP `4xx` responses or XML security rejections.

#### Scenario: Transient Provider C fault recovers on retry

- GIVEN Provider C returns HTTP `503` twice then HTTP `200` on attempt 3
- WHEN the adapter queries with retry limit `>= 3`
- THEN attempt 3 succeeds and returns normalized Provider C slots

#### Scenario: Deterministic 4xx error is not retried

- GIVEN Provider A returns HTTP `400`
- WHEN the Provider A adapter queries availability
- THEN it fails immediately without retrying and records one attempt

#### Scenario: Timeout exhaustion isolates slow provider

- GIVEN Provider C exceeds read timeout on all retry attempts
- WHEN Scatter-Gather queries Providers A, B, and C
- THEN Provider C fails after bounded retries while A and B succeed (`PARTIAL`)

### Requirement: Per-Provider Circuit Breaker Isolation

Each provider MUST use an independent circuit breaker (`CLOSED`, `OPEN`, `HALF_OPEN`) with configurable failure threshold and cooldown. While `OPEN`, calls MUST fail fast without network I/O and MUST NOT impact healthy providers.

#### Scenario: Circuit opens after consecutive failures

- GIVEN Provider C hits its consecutive failure threshold
- WHEN another request arrives during cooldown
- THEN Provider C fails fast with zero network calls while A and B return `PARTIAL`

#### Scenario: Circuit recovers via HALF_OPEN probe

- GIVEN Provider C's circuit is `OPEN` and cooldown has elapsed
- WHEN the next probe executes in `HALF_OPEN` and returns HTTP `200`
- THEN the circuit transitions to `CLOSED` and resumes traffic
