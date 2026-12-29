# ADR 0022: Management API Versioning, Contract, and Authentication Model

- **Status:** Accepted
- **Date:** 2026-12-29
- **Phase:** Phase 7 — Management API (`p7-api-design`)

## Context

Phase 7 introduces a stable, versioned HTTP management API on top of the existing FastAPI
application (`src/agent/main.py`) to manage agents, configurations, schedules, queued tasks,
and execution history.

Per Phase 7 acceptance criteria (`docs/architecture/phase-acceptance-criteria.md`), the URL
versioning scheme and authentication technology must be recorded in an ADR before
implementation, the existing `GET /health` endpoint must remain intact, default local
configuration must bind to `127.0.0.1`, and management endpoints must enforce permission
checks.

## Decisions

### 1. URL Path Versioning

- All management API endpoints are mounted under the explicit prefix `/api/v1`.
- `GET /health` remains **unversioned** at the root path for liveness checks and full backward
  compatibility with Phase 0–6 tooling.
- OpenAPI schema is served at `/openapi.json`, interactive docs at `/docs`, and ReDoc at
  `/redoc`.
- Every endpoint response includes `X-API-Version: 1` (or the active major version).

### 2. Compatibility and Deprecation Policy

- **Additive changes** (new optional request fields with defaults, new response fields, new
  endpoints, new error codes) are allowed within `v1` without bumping the major version.
- **Breaking changes** (removing or renaming fields/endpoints, tightening existing required
  inputs, changing status-code semantics, or changing auth requirements on existing routes)
  require a new major prefix (`/api/v2`).
- Deprecated `v1` endpoints must set `Deprecation: true` and a `Sunset` HTTP header (RFC 8594)
  and remain documented in OpenAPI before removal in a subsequent major version.

### 3. Authentication and Authorization Model

- Local-first deployment (`ADR 0009`): default bind host remains `127.0.0.1`. Binding to a
  non-loopback address requires explicit configuration and enabled authentication.
- All `/api/v1/*` endpoints require a bearer token passed in `Authorization: Bearer <token>`,
  except explicitly documented public read-only metadata endpoints (none by default; `/health`
  remains outside `/api/v1`).
- Tokens are verified in constant time against SHA-256 digests (`hmac.compare_digest`); raw
  tokens are never stored in memory logs, audit events, or error messages.
- Each token carries an explicit principal identity (`actor_id`) and a minimal set of
  permission scopes (`agents:read`, `agents:write`, `tasks:read`, `tasks:write`,
  `executions:read`, `admin`).
- Missing or invalid credentials return `401 Unauthorized` with `WWW-Authenticate: Bearer`.
- Valid credentials lacking the required scope return `403 Forbidden`.
- Authentication and authorization failures are fail-closed and auditable via `AuditLog`
  without leaking token material.

### 4. Standard Error Envelope

All non-2xx API responses (including validation, auth, conflict, and not-found errors) follow
a uniform JSON envelope:

```json
{
  "error": {
    "code": "not_found",
    "message": "Agent not found.",
    "details": {}
  },
  "request_id": "req-..."
}
```

## Consequences

- Clients have a predictable, versioned contract with clear compatibility guarantees.
- Existing `GET /health` probes keep working unchanged.
- `p7-agent-api`, `p7-task-api`, `p7-execution-api`, `p7-auth`, `p7-docs`, and `p7-tests`
  must implement and verify strictly against this ADR and
  `docs/architecture/api-contract.md`.
