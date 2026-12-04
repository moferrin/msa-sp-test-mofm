# Branch Directory Specification

## Purpose

Define BIAN *Branch Location Management* and *Location Data Management* capabilities for discovering enabled Banco Pichincha commercial branches by geographic attributes and supported servicing types.

## Requirements

### Requirement: Enabled Branch Listing and Filtering

The system MUST expose a branch directory listing operation supporting optional filters: `city`, `province`, `region`, and `service_type` (`ACCOUNT_OPENING`, `CREDITS`, `INVESTMENTS`). Multiple filters MUST combine with logical AND semantics. Geographic text filters SHALL be trimmed and matched case-insensitively. Standard directory responses MUST include only enabled branches.

| Filter | Type | Matching Rule |
|---|---|---|
| `city` | string | Case-insensitive exact match after trimming |
| `province` | string | Case-insensitive exact match after trimming |
| `region` | string | Case-insensitive exact match after trimming |
| `service_type` | enum | Branch supports requested commercial service |

#### Scenario: List all enabled branches without filters

- GIVEN the catalog contains enabled and disabled commercial branches
- WHEN a client requests the branch directory with no query parameters
- THEN the system returns HTTP `200` with all enabled branches and excludes disabled branches
- AND each branch entry includes `branch_id`, name, `city`, `province`, `region`, address, operating hours, and `service_types`

#### Scenario: Filter branches by geography and service type

- GIVEN enabled branches exist across Quito and Guayaquil with varying services
- WHEN a client filters by `city=quito` and `service_type=CREDITS`
- THEN the system returns HTTP `200` containing only enabled branches in Quito that offer `CREDITS`

#### Scenario: Valid filters match no enabled branches

- GIVEN no enabled branch exists in `city=Loja` offering `INVESTMENTS`
- WHEN a client queries with `city=Loja` and `service_type=INVESTMENTS`
- THEN the system returns HTTP `200` with an empty `branches` list

#### Scenario: Disabled branch excluded despite matching filters

- GIVEN branch `BR-OLD` is in `city=Quito` with `CREDITS` but has status `DISABLED`
- WHEN a client queries `city=Quito` and `service_type=CREDITS`
- THEN `BR-OLD` is omitted from the response

### Requirement: Single Branch Detail Lookup

The system SHOULD expose a single-branch lookup operation by `branch_id` returning full location metadata and supported service types. When `branch_id` does not exist or is disabled, the system MUST return HTTP `404` with RFC 7807 `ProblemDetails`.

#### Scenario: Retrieve existing enabled branch

- GIVEN an enabled branch `BR-001` exists in the branch directory
- WHEN a client requests details for `BR-001`
- THEN the system returns HTTP `200` with complete branch metadata and supported `service_types`

#### Scenario: Unknown branch identifier

- GIVEN `BR-UNKNOWN` does not exist in the branch directory
- WHEN a client requests details for `BR-UNKNOWN`
- THEN the system returns HTTP `404` with `application/problem+json`

### Requirement: Directory Filter Validation

The system MUST reject unsupported `service_type` values and malformed geographic filter inputs (invalid characters or excessive length) with HTTP `422` RFC 7807 `ProblemDetails`.

#### Scenario: Unsupported service type filter rejected

- GIVEN supported service types are `ACCOUNT_OPENING`, `CREDITS`, and `INVESTMENTS`
- WHEN a client queries the directory with `service_type=MORTGAGES`
- THEN the system returns HTTP `422` with RFC 7807 field validation error details

#### Scenario: Whitespace-padded geographic filter normalized

- GIVEN an enabled branch exists in `province=Pichincha`
- WHEN a client queries with `province=  pichincha  `
- THEN the system trims and normalizes the filter and returns matching Pichincha branches with HTTP `200`
