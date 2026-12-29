"""Contract, auth, and OpenAPI compatibility tests for p7-task-api, p7-execution-api, p7-docs."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from agent.api.auth import (
    SCOPE_AGENTS_WRITE,
    SCOPE_EXECUTIONS_READ,
    SCOPE_TASKS_READ,
    SCOPE_TASKS_WRITE,
    ApiToken,
    TokenRegistry,
    hash_token,
)
from agent.db.models import Execution, Task
from agent.db.session import Database
from agent.main import create_app

TASKS_READ_TOKEN = "tasks-read-token-0001"
TASKS_WRITE_TOKEN = "tasks-write-token-0002"
EXEC_READ_TOKEN = "exec-read-token-0003"
AGENT_WRITE_TOKEN = "agent-write-token-0004"


def _migrate_sqlite(tmp_path: Path) -> Database:
    db_path = tmp_path / "tasks_api_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    config = Config("alembic.ini")
    config.attributes["database_url"] = db_url
    command.upgrade(config, "head")
    return Database(db_url)


@pytest.fixture
def env(tmp_path: Path) -> Iterator[tuple[TestClient, Database]]:
    database = _migrate_sqlite(tmp_path)
    registry = TokenRegistry(
        [
            ApiToken("task-reader", hash_token(TASKS_READ_TOKEN), frozenset({SCOPE_TASKS_READ})),
            ApiToken(
                "task-writer",
                hash_token(TASKS_WRITE_TOKEN),
                frozenset({SCOPE_TASKS_READ, SCOPE_TASKS_WRITE}),
            ),
            ApiToken(
                "exec-reader",
                hash_token(EXEC_READ_TOKEN),
                frozenset({SCOPE_EXECUTIONS_READ}),
            ),
            ApiToken(
                "agent-writer",
                hash_token(AGENT_WRITE_TOKEN),
                frozenset({SCOPE_AGENTS_WRITE}),
            ),
        ]
    )
    app = create_app(database=database, token_registry=registry)
    with TestClient(app) as client:
        yield client, database
    database.dispose()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_enabled_agent(client: TestClient) -> str:
    created = client.post(
        "/api/v1/agents",
        json={"name": f"agent-{uuid4().hex[:6]}"},
        headers=_headers(AGENT_WRITE_TOKEN),
    )
    assert created.status_code == 201
    agent_id = created.json()["agent_id"]
    enabled = client.post(
        f"/api/v1/agents/{agent_id}/state",
        json={"action": "enable"},
        headers=_headers(AGENT_WRITE_TOKEN),
    )
    assert enabled.status_code == 200
    return str(agent_id)


def test_schedules_and_tasks_lifecycle(env: tuple[TestClient, Database]) -> None:
    client, _ = env
    agent_id = _create_enabled_agent(client)

    # Scope enforcement
    denied = client.post(
        "/api/v1/tasks",
        json={"agent_id": agent_id, "task_type": "core.echo"},
        headers=_headers(TASKS_READ_TOKEN),
    )
    assert denied.status_code == 403

    # Schedule create, list, disable, enable
    sched_res = client.post(
        "/api/v1/schedules",
        json={
            "agent_id": agent_id,
            "name": "hourly-sync",
            "task_type": "core.echo",
            "schedule_kind": "interval",
            "trigger_document": {"seconds": 3600},
            "timezone": "UTC",
        },
        headers=_headers(TASKS_WRITE_TOKEN),
    )
    assert sched_res.status_code == 201
    schedule_id = sched_res.json()["schedule_id"]
    assert sched_res.json()["status"] == "active"

    sched_list = client.get(
        f"/api/v1/schedules?agent_id={agent_id}&status=active",
        headers=_headers(TASKS_READ_TOKEN),
    )
    assert sched_list.status_code == 200
    assert sched_list.json()["total"] == 1

    disabled = client.post(
        f"/api/v1/schedules/{schedule_id}/disable",
        headers=_headers(TASKS_WRITE_TOKEN),
    )
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "suspended"

    bad_disable = client.post(
        f"/api/v1/schedules/{schedule_id}/disable",
        headers=_headers(TASKS_WRITE_TOKEN),
    )
    assert bad_disable.status_code == 409

    enabled = client.post(
        f"/api/v1/schedules/{schedule_id}/enable",
        headers=_headers(TASKS_WRITE_TOKEN),
    )
    assert enabled.status_code == 200
    assert enabled.json()["status"] == "active"

    # Task enqueue with Idempotency-Key
    task_payload = {"agent_id": agent_id, "task_type": "core.echo", "input_document": {"x": 1}}
    t1 = client.post(
        "/api/v1/tasks",
        json=task_payload,
        headers={**_headers(TASKS_WRITE_TOKEN), "Idempotency-Key": "idem-1"},
    )
    assert t1.status_code == 201
    task_id = t1.json()["task_id"]
    assert t1.json()["status"] == "queued"
    assert t1.json()["queue_seq"] == 1

    replay = client.post(
        "/api/v1/tasks",
        json=task_payload,
        headers={**_headers(TASKS_WRITE_TOKEN), "Idempotency-Key": "idem-1"},
    )
    assert replay.status_code == 201
    assert replay.json()["task_id"] == task_id

    conflict = client.post(
        "/api/v1/tasks",
        json={"agent_id": agent_id, "task_type": "core.other"},
        headers={**_headers(TASKS_WRITE_TOKEN), "Idempotency-Key": "idem-1"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    # Task cancel
    cancelled = client.post(
        f"/api/v1/tasks/{task_id}/cancel",
        headers=_headers(TASKS_WRITE_TOKEN),
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    bad_cancel = client.post(
        f"/api/v1/tasks/{task_id}/cancel",
        headers=_headers(TASKS_WRITE_TOKEN),
    )
    assert bad_cancel.status_code == 409

    bad_retry = client.post(
        f"/api/v1/tasks/{task_id}/retry",
        headers=_headers(TASKS_WRITE_TOKEN),
    )
    assert bad_retry.status_code == 409


def test_task_retry_and_executions_api(env: tuple[TestClient, Database]) -> None:
    client, database = env
    agent_id = _create_enabled_agent(client)
    now = datetime.now(UTC)
    task_id = str(uuid4())
    execution_id = str(uuid4())

    with database.session_scope() as session:
        session.add(
            Task(
                task_id=task_id,
                agent_id=agent_id,
                source_kind="manual",
                schedule_id=None,
                scheduled_for=None,
                task_type="core.echo",
                task_type_version=1,
                input_document={"msg": "hi"},
                priority=3,
                status="failed",
                retry_policy={"max_attempts": 2, "backoff_seconds": 0},
                timeout_seconds=60,
                attempts_used=1,
                next_attempt_at=None,
                queue_seq=None,
                output_document=None,
                idempotency_key=None,
                idempotency_payload_hash=None,
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Execution(
                execution_id=execution_id,
                task_id=task_id,
                attempt_number=1,
                state="succeeded",
                worker_id="worker-1",
                created_at=now,
                started_at=now,
                finished_at=now,
                duration_ms=42,
                result_document={"answer": "ok", "api_key": "sk-live-1234567890"},
                error_document=None,
                cancellation_requested_at=None,
                cancellation_requested_by=None,
            )
        )

    # Retry failed task
    retried = client.post(
        f"/api/v1/tasks/{task_id}/retry",
        headers=_headers(TASKS_WRITE_TOKEN),
    )
    assert retried.status_code == 200
    assert retried.json()["status"] == "queued"

    # Executions scope check
    denied = client.get("/api/v1/executions", headers=_headers(TASKS_READ_TOKEN))
    assert denied.status_code == 403

    listing = client.get(
        f"/api/v1/executions?agent_id={agent_id}&task_id={task_id}&state=succeeded",
        headers=_headers(EXEC_READ_TOKEN),
    )
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["execution_id"] == execution_id

    fetched = client.get(
        f"/api/v1/executions/{execution_id}",
        headers=_headers(EXEC_READ_TOKEN),
    )
    assert fetched.status_code == 200
    assert fetched.json()["duration_ms"] == 42

    output = client.get(
        f"/api/v1/executions/{execution_id}/output",
        headers=_headers(EXEC_READ_TOKEN),
    )
    assert output.status_code == 200
    assert output.json()["result_document"]["answer"] == "ok"
    assert output.json()["result_document"]["api_key"] == "[REDACTED]"

    missing = client.get(
        f"/api/v1/executions/{uuid4()}",
        headers=_headers(EXEC_READ_TOKEN),
    )
    assert missing.status_code == 404


def test_openapi_schema_lists_all_v1_routes(env: tuple[TestClient, Database]) -> None:
    client, _ = env
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    paths = set(schema.json()["paths"].keys())
    expected = {
        "/health",
        "/api/v1/meta",
        "/api/v1/agents",
        "/api/v1/agents/{agent_id}",
        "/api/v1/agents/{agent_id}/state",
        "/api/v1/agents/{agent_id}/config",
        "/api/v1/schedules",
        "/api/v1/schedules/{schedule_id}",
        "/api/v1/schedules/{schedule_id}/enable",
        "/api/v1/schedules/{schedule_id}/disable",
        "/api/v1/tasks",
        "/api/v1/tasks/{task_id}",
        "/api/v1/tasks/{task_id}/cancel",
        "/api/v1/tasks/{task_id}/retry",
        "/api/v1/executions",
        "/api/v1/executions/{execution_id}",
        "/api/v1/executions/{execution_id}/output",
    }
    assert expected.issubset(paths)
