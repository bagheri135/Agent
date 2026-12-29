"""Tests for MetricsRegistry, DB/Worker metrics, and metrics API endpoints (p8-metrics)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from agent.api.auth import (
    SCOPE_ADMIN,
    ApiToken,
    TokenRegistry,
    hash_token,
)
from agent.audit import AuditLog
from agent.db.models import Agent, AgentConfig, Execution, Task
from agent.db.session import Database
from agent.main import create_app
from agent.metrics import MetricsRegistry, collect_system_metrics, render_prometheus
from agent.secrets import REDACTED
from agent.worker import WorkerManager

ADMIN_TOKEN = "metrics-admin-token-0001"


def _migrate_sqlite(tmp_path: Path) -> Database:
    db_path = tmp_path / "metrics_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    config = Config("alembic.ini")
    config.attributes["database_url"] = db_url
    command.upgrade(config, "head")
    return Database(db_url)


@pytest.fixture
def metrics_env(
    tmp_path: Path,
) -> Iterator[tuple[TestClient, Database, WorkerManager, MetricsRegistry]]:
    database = _migrate_sqlite(tmp_path)
    worker_manager = WorkerManager()
    metrics_registry = MetricsRegistry()
    token_registry = TokenRegistry(
        [ApiToken("root", hash_token(ADMIN_TOKEN), frozenset({SCOPE_ADMIN}))]
    )
    app = create_app(
        database=database,
        token_registry=token_registry,
        audit_log=AuditLog(),
        metrics_registry=metrics_registry,
        worker_manager=worker_manager,
    )
    with TestClient(app) as client:
        yield client, database, worker_manager, metrics_registry
    database.dispose()


def test_metrics_registry_counters_gauges_observations_and_redaction() -> None:
    registry = MetricsRegistry()
    registry.increment("jobs_total", labels={"queue": "default"})
    registry.increment("jobs_total", 2, labels={"queue": "default"})
    registry.set_gauge("memory_mb", 128.5, labels={"api_key": "never-expose"})
    registry.observe("job_duration_ms", 10.0, labels={"job": "sync"})
    registry.observe("job_duration_ms", 30.0, labels={"job": "sync"})

    snap = registry.snapshot()
    assert snap["uptime_seconds"] >= 0.0
    assert snap["counters"] == [
        {"name": "jobs_total", "labels": {"queue": "default"}, "value": 3.0}
    ]
    assert snap["gauges"] == [
        {"name": "memory_mb", "labels": {"api_key": REDACTED}, "value": 128.5}
    ]
    assert snap["observations"] == [
        {
            "name": "job_duration_ms",
            "labels": {"job": "sync"},
            "count": 2,
            "sum": 40.0,
            "min": 10.0,
            "max": 30.0,
            "avg": 20.0,
        }
    ]

    with pytest.raises(ValueError):
        registry.increment("bad_counter", -1)
    with pytest.raises(ValueError):
        registry.observe("bad_obs", -5)


def test_collect_system_metrics_and_prometheus_output(
    metrics_env: tuple[TestClient, Database, WorkerManager, MetricsRegistry],
) -> None:
    client, database, worker_manager, registry = metrics_env
    w1 = worker_manager.register_worker(capacity=4)
    worker_manager.start_worker(w1.worker_id)
    worker_manager.complete_registration(w1.worker_id)

    now = datetime.now(tz=UTC)
    agent_id = str(uuid4())
    t1_id = str(uuid4())
    t2_id = str(uuid4())
    with database.session_scope() as session:
        session.add(
            AgentConfig(
                agent_id=agent_id,
                schema_version=1,
                revision=1,
                config_document={},
                updated_at=now,
            )
        )
        session.add(
            Agent(
                agent_id=agent_id,
                config_id=agent_id,
                name="obs-agent",
                name_key="obs-agent",
                description="Observability test agent",
                status="enabled",
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Task(
                task_id=t1_id,
                agent_id=agent_id,
                source_kind="manual",
                task_type="demo",
                task_type_version=1,
                input_document={},
                priority=1,
                status="queued",
                retry_policy={"max_attempts": 1, "backoff_seconds": 0},
                timeout_seconds=30,
                attempts_used=0,
                queue_seq=1,
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            Task(
                task_id=t2_id,
                agent_id=agent_id,
                source_kind="manual",
                task_type="demo",
                task_type_version=1,
                input_document={},
                priority=1,
                status="succeeded",
                retry_policy={"max_attempts": 1, "backoff_seconds": 0},
                timeout_seconds=30,
                attempts_used=1,
                queue_seq=None,
                output_document={"ok": True},
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Execution(
                execution_id=str(uuid4()),
                task_id=t2_id,
                attempt_number=1,
                state="succeeded",
                worker_id=str(w1.worker_id),
                created_at=now,
                started_at=now,
                finished_at=now + timedelta(milliseconds=250),
                duration_ms=250,
                result_document={"ok": True},
            )
        )

    # Unauthenticated access is rejected
    assert client.get("/api/v1/metrics").status_code == 401
    assert client.get("/api/v1/metrics/prometheus").status_code == 401

    # Unversioned health check stays open
    assert client.get("/health").status_code == 200

    headers = {"Authorization": f"Bearer {ADMIN_TOKEN}"}
    res = client.get("/api/v1/metrics", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["health"]["status"] == "ok"
    assert body["health"]["database"] == "ok"
    assert body["agents"]["total"] == 1
    assert body["agents"]["by_status"]["enabled"] == 1
    assert body["queue"]["depth"] == 1
    assert body["queue"]["total_tasks"] == 2
    assert body["executions"]["by_state"]["succeeded"] == 1
    assert body["executions"]["avg_duration_ms"] == 250.0
    assert body["executions"]["max_duration_ms"] == 250.0
    assert body["workers"]["total"] == 1
    assert body["workers"]["by_state"]["ready"] == 1
    assert body["workers"]["capacity"] == 4
    assert body["workers"]["free_capacity"] == 4

    prom_res = client.get("/api/v1/metrics/prometheus", headers=headers)
    assert prom_res.status_code == 200
    assert "text/plain" in prom_res.headers["content-type"]
    text = prom_res.text
    assert "agent_up 1" in text
    assert "agent_queue_depth 1" in text
    assert 'agent_workers_total{state="ready"} 1' in text
    assert "agent_http_requests_total" in text

    # Direct helper check
    with database.session_scope() as session:
        direct = collect_system_metrics(
            session=session, worker_manager=worker_manager, registry=registry
        )
    rendered = render_prometheus(direct)
    assert "agent_execution_duration_ms_max 250.0" in rendered
