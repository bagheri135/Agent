# Management API Contract (`v1`)

- **Status:** Design approved for Phase 7 (`p7-api-design`).
- **Governing ADR:** [ADR 0022](../decisions/0022-management-api-versioning-and-auth.md)
- **Base prefix:** `/api/v1` (except unversioned `GET /health`)
- **Default binding:** `127.0.0.1` (non-loopback binding requires explicit config and auth)

## 1. Common Conventions

- **Content type:** `application/json; charset=utf-8`.
- **Timestamps:** ISO 8601 UTC (`2026-12-29T00:00:00Z`).
- **Headers:**
  - Request: `Authorization: Bearer <token>` (required on all `/api/v1/*` routes),
    optional `X-Request-ID`, optional `Idempotency-Key` on mutating enqueue endpoints.
  - Response: `X-API-Version: 1`, `X-Request-ID` (echoed or generated).
- **Pagination:** list endpoints accept `limit` (default `50`, range `1..200`) and `offset`
  (default `0`, `>= 0`) and return:
  ```json
  {
    "items": [],
    "total": 0,
    "limit": 50,
    "offset": 0
  }
  ```
- **Error envelope:**
  ```json
  {
    "error": {
      "code": "validation_error",
      "message": "Request validation failed.",
      "details": {}
    },
    "request_id": "req-..."
  }
  ```
- **Standard status codes:** `200 OK`, `201 Created`, `400 Bad Request`, `401 Unauthorized`,
  `403 Forbidden`, `404 Not Found`, `409 Conflict`, `422 Unprocessable Entity`,
  `500 Internal Server Error`.

## 2. System Endpoints

| Method | Path | Auth Scope | Purpose |
|---|---|---|---|
| `GET` | `/health` | None (public) | Unversioned liveness check (`status`, `service`, `version`). |
| `GET` | `/api/v1/meta` | Any valid token | Returns API major version, service name, and active version. |

## 3. Agents & Configuration (`p7-agent-api`)

| Method | Path | Auth Scope | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/agents` | `agents:read` | List registered agents (optional `state` filter, paginated). |
| `POST` | `/api/v1/agents` | `agents:write` | Register a new agent (`201 Created`, `409` on duplicate name). |
| `GET` | `/api/v1/agents/{agent_id}` | `agents:read` | Fetch a single agent record (`404` if missing). |
| `PATCH` | `/api/v1/agents/{agent_id}` | `agents:write` | Update mutable agent metadata (`description`). |
| `POST` | `/api/v1/agents/{agent_id}/state` | `agents:write` | Apply an allowed lifecycle transition (`enable`, `disable`, `archive`). Returns `409` on invalid transition. |
| `GET` | `/api/v1/agents/{agent_id}/config` | `agents:read` | Fetch active configuration and revision. Secret keys are never returned raw. |
| `PUT` | `/api/v1/agents/{agent_id}/config` | `agents:write` | Replace configuration with optimistic concurrency (`expected_revision`). Returns `409` on revision conflict or read-only agent. |

## 4. Schedules, Queue & Task Control (`p7-task-api`)

| Method | Path | Auth Scope | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/schedules` | `tasks:read` | List schedules (optional `agent_id`, `enabled` filters, paginated). |
| `POST` | `/api/v1/schedules` | `tasks:write` | Create a cron/interval/one-time schedule (`201 Created`). |
| `GET` | `/api/v1/schedules/{schedule_id}` | `tasks:read` | Fetch a single schedule. |
| `POST` | `/api/v1/schedules/{schedule_id}/enable` | `tasks:write` | Enable a schedule. |
| `POST` | `/api/v1/schedules/{schedule_id}/disable` | `tasks:write` | Disable a schedule. |
| `GET` | `/api/v1/tasks` | `tasks:read` | List tasks (optional `agent_id`, `status`, `schedule_id` filters, paginated). |
| `POST` | `/api/v1/tasks` | `tasks:write` | Enqueue a task manually (`201 Created`; supports `Idempotency-Key`, `409` on conflicting reuse). |
| `GET` | `/api/v1/tasks/{task_id}` | `tasks:read` | Fetch a single task and its current state. |
| `POST` | `/api/v1/tasks/{task_id}/cancel` | `tasks:write` | Request cancellation of a queued or running task (`409` if terminal). |
| `POST` | `/api/v1/tasks/{task_id}/retry` | `tasks:write` | Re-queue a failed/timed-out task when allowed (`409` if invalid state). |

## 5. Execution History, Output & Status (`p7-execution-api`)

| Method | Path | Auth Scope | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/executions` | `executions:read` | List task execution attempts/records (filters: `agent_id`, `task_id`, `status`, paginated). |
| `GET` | `/api/v1/executions/{execution_id}` | `executions:read` | Fetch a single execution record including status, timings, and error summary. |
| `GET` | `/api/v1/executions/{execution_id}/output` | `executions:read` | Fetch redacted execution output payload and metadata. |

## 6. Security & Non-Leakage Rules

- Secret values and credential-named keys are redacted before leaving any response body.
- Failed auth or scope checks never reveal whether an arbitrary resource ID exists.
- `admin` scope implies all listed scopes.
- Every endpoint must have at least one success test and one failure test in `p7-tests`.
