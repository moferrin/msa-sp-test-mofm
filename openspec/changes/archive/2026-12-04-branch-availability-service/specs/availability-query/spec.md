# Availability Query Specification

## Purpose

Define BIAN *Branch Location Operations* commercial servicing availability queries (`ACCOUNT_OPENING`, `CREDITS`, `INVESTMENTS`), concurrent Scatter-Gather aggregation across external providers, and `COMPLETE`/`PARTIAL` graceful degradation.

## Requirements

### Requirement: BIAN-Aligned Availability Endpoint

The system MUST expose an availability query operation aligned with BIAN *Branch Location Operations* accepting `branch_id`, `date` (ISO 8601 `YYYY-MM-DD`), and optional `service_type` (`ACCOUNT_OPENING`, `CREDITS`, `INVESTMENTS`). When `service_type` is omitted, the system SHALL query all commercial service types enabled for that branch. The system MUST validate branch existence and active status before provider fan-out.

#### Scenario: Query availability for a specific service type

- GIVEN an enabled branch `BR-001` offering `ACCOUNT_OPENING` and a valid future date
- WHEN a client queries availability for `branch_id=BR-001`, `date=2026-12-10`, and `service_type=ACCOUNT_OPENING`
- THEN the system returns HTTP `200` with `completeness_status: "COMPLETE"`
- AND the response contains normalized `ACCOUNT_OPENING` slots sorted by start time

#### Scenario: Query availability without service type filter

- GIVEN an enabled branch `BR-001` offering `ACCOUNT_OPENING` and `CREDITS`
- WHEN a client queries availability for `branch_id=BR-001` and `date=2026-12-10` without `service_type`
- THEN the system aggregates and returns slots for all enabled service types at `BR-001`

#### Scenario: Query availability for unknown or inactive branch

- GIVEN `branch_id=BR-999` does not exist or is disabled in the branch directory
- WHEN a client queries availability for `BR-999`
- THEN the system returns HTTP `404` with RFC 7807 `ProblemDetails`
- AND no external provider requests are dispatched

### Requirement: Scatter-Gather Aggregation and Normalization

The system SHALL dispatch requests to all configured providers concurrently (Scatter-Gather) and normalize heterogeneous slot payloads into a unified schema containing slot start/end times, `service_type`, availability status, and `provider_id`. Consolidated slots MUST be ordered chronologically by start time.

#### Scenario: Successful multi-provider aggregation

- GIVEN Providers A, B, and C each respond with valid slots for `BR-001`
- WHEN an availability query executes
- THEN the system invokes all three providers concurrently and merges their normalized slots in chronological order
- AND sets `completeness_status` to `"COMPLETE"` with an empty `warnings` list

#### Scenario: No open slots available on requested date

- GIVEN all providers succeed and report zero available slots for `BR-001` on `2026-12-10`
- WHEN an availability query executes
- THEN the system returns HTTP `200` with an empty `slots` array and `completeness_status: "COMPLETE"`

### Requirement: Graceful Partial Degradation

When at least one provider succeeds and one or more providers fail, time out, or have an open circuit breaker, the system MUST return HTTP `200` with `completeness_status: "PARTIAL"`, slots from healthy providers, and structured `warnings` identifying each failed provider. When all providers fail, the system SHALL return HTTP `503 Service Unavailable` with RFC 7807 `ProblemDetails`.

#### Scenario: Partial degradation when one provider fails

- GIVEN Providers A and B return valid slots while Provider C times out
- WHEN a client queries availability for `BR-001`
- THEN the system returns HTTP `200` with `completeness_status: "PARTIAL"`
- AND returns slots from Providers A and B plus a warning entry naming Provider C

#### Scenario: Total provider unavailability

- GIVEN Providers A, B, and C all fail or have open circuit breakers
- WHEN a client queries availability for `BR-001`
- THEN the system returns HTTP `503` with `application/problem+json`
- AND returns no fabricated availability slots

### Requirement: Query Date Boundary Validation

The system MUST reject dates earlier than the current service date or beyond the configured booking horizon with HTTP `422` RFC 7807 `ProblemDetails` before querying providers.

#### Scenario: Past date rejected before fan-out

- GIVEN the current service date is `2026-12-04`
- WHEN a client queries availability with `date=2026-12-01`
- THEN the system returns HTTP `422` with field-level RFC 7807 validation detail
- AND dispatches zero upstream provider calls
