"""Tests for Phase 8 observability: status, failures, alerts, resources, and redaction."""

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
from agent.observability import (
    AlertEvent,
    AlertManager,
    ModelUsageTracker,
    collect_agent_status_snapshot,
    collect_failure_report,
    collect_resource_usage,
)
from agent.secrets import REDACTED

ADMIN_TOKEN = "obs-admin-token-0001"
SECRET_KEY = "sk-test-super-secret-value-123456"


def _migrate_sqlite(tmp_path: Path) -> Database:
    db_path = tmp_path / "obs_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    config = Config("alembic.ini")
    config.attributes["database_url"] = db_url
    command.upgrade(config, "head")
    return Database(db_url)


@pytest.fixture
def obs_env(
    tmp_path: Path,
) -> Iterator[tuple[TestClient, Database, AlertManager, ModelUsageTracker]]:
    database = _migrate_sqlite(tmp_path)
    alert_manager = AlertManager()
    model_usage_tracker = ModelUsageTracker()
    token_registry = TokenRegistry(
        [ApiToken("root", hash_token(ADMIN_TOKEN), frozenset({SCOPE_ADMIN}))]
    )
    app = create_app(
        database=database,
        token_registry=token_registry,
        audit_log=AuditLog(),
        alert_manager=alert_manager,
        model_usage_tracker=model_usage_tracker,
    )
    with TestClient(app) as client:
        yield client, database, alert_manager, model_usage_tracker
    database.dispose()


def test_observability_endpoints_require_auth(
    obs_env: tuple[TestClient, Database, AlertManager, ModelUsageTracker],
) -> None:
    client, _, _, _ = obs_env
    assert client.get("/api/v1/observability/agents").status_code == 401
    assert client.get("/api/v1/observability/failures").status_code == 401
    assert client.get("/api/v1/observability/alerts").status_code == 401
    assert client.post("/api/v1/observability/alerts/missing/acknowledge").status_code == 401
    assert client.get("/api/v1/observability/resources").status_code == 401


def test_agent_status_and_failure_reports_and_redaction(
    obs_env: tuple[TestClient, Database, AlertManager, ModelUsageTracker],
) -> None:
    client, database, _, _ = obs_env
    now = datetime.now(tz=UTC)
    agent_enabled_id = str(uuid4())
    agent_disabled_id = str(uuid4())
    t_running_id = str(uuid4())
    t_failed_id = str(uuid4())
    t_slow_id = str(uuid4())
    t_retry_id = str(uuid4())

    with database.session_scope() as session:
        for aid, name, status_val in [
            (agent_enabled_id, "enabled-agent", "enabled"),
            (agent_disabled_id, "disabled-agent", "disabled"),
        ]:
            session.add(
                AgentConfig(
                    agent_id=aid,
                    schema_version=1,
                    revision=1,
                    config_document={},
                    updated_at=now,
                )
            )
            session.add(
                Agent(
                    agent_id=aid,
                    config_id=aid,
                    name=name,
                    name_key=name,
                    description="Obs test agent",
                    status=status_val,
                    created_at=now,
                    updated_at=now,
                )
            )
        session.flush()

        session.add(
            Task(
                task_id=t_running_id,
                agent_id=agent_enabled_id,
                source_kind="manual",
                task_type="demo",
                task_type_version=1,
                input_document={},
                priority=1,
                status="running",
                retry_policy={"max_attempts": 3, "backoff_seconds": 1},
                timeout_seconds=120,
                attempts_used=1,
                queue_seq=None,
                created_at=now - timedelta(seconds=60),
                updated_at=now,
            )
        )
        session.add(
            Task(
                task_id=t_failed_id,
                agent_id=agent_enabled_id,
                source_kind="manual",
                task_type="demo",
                task_type_version=1,
                input_document={},
                priority=1,
                status="failed",
                retry_policy={"max_attempts": 3, "backoff_seconds": 1},
                timeout_seconds=60,
                attempts_used=3,
                queue_seq=None,
                created_at=now - timedelta(seconds=90),
                updated_at=now,
            )
        )
        session.add(
            Task(
                task_id=t_slow_id,
                agent_id=agent_enabled_id,
                source_kind="manual",
                task_type="demo",
                task_type_version=1,
                input_document={},
                priority=1,
                status="succeeded",
                retry_policy={"max_attempts": 1, "backoff_seconds": 0},
                timeout_seconds=120,
                attempts_used=1,
                queue_seq=None,
                output_document={"ok": True},
                created_at=now - timedelta(seconds=120),
                updated_at=now,
            )
        )
        session.add(
            Task(
                task_id=t_retry_id,
                agent_id=agent_disabled_id,
                source_kind="manual",
                task_type="demo",
                task_type_version=1,
                input_document={},
                priority=2,
                status="queued",
                retry_policy={"max_attempts": 3, "backoff_seconds": 5},
                timeout_seconds=60,
                attempts_used=2,
                queue_seq=1,
                next_attempt_at=now + timedelta(seconds=10),
                created_at=now - timedelta(seconds=30),
                updated_at=now,
            )
        )
        session.flush()

        session.add(
            Execution(
                execution_id=str(uuid4()),
                task_id=t_running_id,
                attempt_number=1,
                state="running",
                worker_id="worker-1",
                created_at=now - timedelta(seconds=60),
                started_at=now - timedelta(seconds=60),
            )
        )
        session.add(
            Execution(
                execution_id=str(uuid4()),
                task_id=t_failed_id,
                attempt_number=3,
                state="failed",
                worker_id="worker-1",
                created_at=now - timedelta(seconds=45),
                started_at=now - timedelta(seconds=45),
                finished_at=now - timedelta(seconds=40),
                duration_ms=5000,
                error_document={
                    "message": f"Upstream failed with key {SECRET_KEY}",
                    "api_key": SECRET_KEY,
                },
            )
        )
        session.add(
            Execution(
                execution_id=str(uuid4()),
                task_id=t_slow_id,
                attempt_number=1,
                state="succeeded",
                worker_id="worker-2",
                created_at=now - timedelta(seconds=100),
                started_at=now - timedelta(seconds=100),
                finished_at=now - timedelta(seconds=55),
                duration_ms=45_000,
                result_document={"ok": True},
            )
        )

    headers = {"Authorization": f"Bearer {ADMIN_TOKEN}"}

    status_res = client.get("/api/v1/observability/agents?active_only=true", headers=headers)
    assert status_res.status_code == 200
    status_body = status_res.json()
    assert status_body["summary"]["total_agents"] == 1
    assert status_body["summary"]["by_status"]["enabled"] == 1
    assert status_body["summary"]["running_executions"] == 1
    agent_row = status_body["agents"][0]
    assert agent_row["agent_id"] == agent_enabled_id
    assert agent_row["active_executions"] == 1
    assert agent_row["tasks"]["running"] == 1
    assert agent_row["tasks"]["failed"] == 1
    assert agent_row["tasks"]["succeeded"] == 1

    fail_res = client.get(
        "/api/v1/observability/failures?long_running_threshold_ms=30000",
        headers=headers,
    )
    assert fail_res.status_code == 200
    fail_body = fail_res.json()
    assert fail_body["summary"]["failed_executions"] == 1
    assert fail_body["summary"]["retried_tasks"] == 2
    assert fail_body["summary"]["long_running_active"] == 1
    assert fail_body["summary"]["long_running_completed"] == 1

    # Secret must never leak from failed execution error documents
    error_doc = fail_body["failed_executions"][0]["error"]
    assert SECRET_KEY not in str(error_doc)
    assert error_doc["api_key"] == REDACTED

    # Direct helper sanity checks
    with database.session_scope() as session:
        full_status = collect_agent_status_snapshot(session)
        assert full_status["summary"]["total_agents"] == 2
        direct_report = collect_failure_report(session, long_running_threshold_ms=30_000)
        assert direct_report["summary"]["long_running_completed"] == 1


def test_alerts_subscribers_redaction_dedupe_and_ack(
    obs_env: tuple[TestClient, Database, AlertManager, ModelUsageTracker],
) -> None:
    client, _, manager, _ = obs_env
    received: list[AlertEvent] = []

    def _failing_subscriber(_: AlertEvent) -> None:
        raise RuntimeError("subscriber boom")

    manager.subscribe(_failing_subscriber)
    manager.subscribe(received.append)

    first = manager.emit(
        rule_name="api_error",
        severity="critical",
        message=f"Failed call with token={SECRET_KEY}",
        details={"authorization": f"Bearer {SECRET_KEY}", "count": 3},
        dedupe_seconds=60.0,
    )
    assert first is not None
    # Deduplicated inside cooldown window
    second = manager.emit(
        rule_name="api_error",
        severity="critical",
        message="Duplicate inside window",
        dedupe_seconds=60.0,
    )
    assert second is None
    assert len(received) == 1
    assert SECRET_KEY not in first.message
    assert SECRET_KEY not in str(first.details)

    emitted = manager.evaluate_thresholds(
        queue_depth=150,
        failed_executions=10,
        long_running_active=4,
        disk_used_percent=95.0,
        memory_used_percent=92.5,
        dedupe_seconds=0.0,
    )
    assert len(emitted) == 5

    headers = {"Authorization": f"Bearer {ADMIN_TOKEN}"}
    list_res = client.get("/api/v1/observability/alerts?severity=critical", headers=headers)
    assert list_res.status_code == 200
    crit_events = list_res.json()["events"]
    assert len(crit_events) >= 2
    assert SECRET_KEY not in list_res.text

    ack_res = client.post(
        f"/api/v1/observability/alerts/{first.event_id}/acknowledge",
        headers=headers,
    )
    assert ack_res.status_code == 200
    assert ack_res.json() == {"event_id": first.event_id, "acknowledged": True}

    unack_res = client.get("/api/v1/observability/alerts?acknowledged=false", headers=headers)
    assert all(e["event_id"] != first.event_id for e in unack_res.json()["events"])

    missing_res = client.post(
        "/api/v1/observability/alerts/does-not-exist/acknowledge",
        headers=headers,
    )
    assert missing_res.status_code == 404


def test_resource_usage_and_model_tracker(
    obs_env: tuple[TestClient, Database, AlertManager, ModelUsageTracker],
    tmp_path: Path,
) -> None:
    client, _, _, tracker = obs_env
    tracker.record(
        provider="openai",
        model="gpt-4o-mini",
        prompt_tokens=120,
        completion_tokens=45,
        duration_ms=320.5,
    )
    tracker.record(
        provider="openai",
        model="gpt-4o-mini",
        prompt_tokens=80,
        completion_tokens=0,
        duration_ms=100.0,
        error=True,
    )

    headers = {"Authorization": f"Bearer {ADMIN_TOKEN}"}
    res = client.get("/api/v1/observability/resources", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["cpu"]["logical_cores"] is None or body["cpu"]["logical_cores"] >= 1
    assert body["disk"]["total_bytes"] is not None and body["disk"]["total_bytes"] > 0
    assert body["models"]["total_calls"] == 2
    assert body["models"]["total_tokens"] == 245
    assert body["models"]["total_errors"] == 1
    assert body["models"]["by_model"][0]["model"] == "gpt-4o-mini"

    direct = collect_resource_usage(disk_path=tmp_path, model_usage=tracker)
    assert direct["disk"]["path"] == str(tmp_path)
    assert direct["models"]["total_calls"] == 2
