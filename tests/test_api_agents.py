"""Contract, auth, and error-envelope tests for Management API v1 (`p7-auth`, `p7-agent-api`)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from agent.api.auth import (
    SCOPE_ADMIN,
    SCOPE_AGENTS_READ,
    SCOPE_AGENTS_WRITE,
    ApiToken,
    TokenRegistry,
    hash_token,
)
from agent.audit import AuditLog
from agent.db.session import Database
from agent.main import create_app

READ_TOKEN = "test-read-token-0001"
WRITE_TOKEN = "test-write-token-0002"
ADMIN_TOKEN = "test-admin-token-0003"


def _migrate_sqlite(tmp_path: Path) -> Database:
    db_path = tmp_path / "api_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    config = Config("alembic.ini")
    config.attributes["database_url"] = db_url
    command.upgrade(config, "head")
    return Database(db_url)


@pytest.fixture
def api_env(tmp_path: Path) -> Iterator[tuple[TestClient, AuditLog]]:
    database = _migrate_sqlite(tmp_path)
    audit_log = AuditLog()
    registry = TokenRegistry(
        [
            ApiToken("reader", hash_token(READ_TOKEN), frozenset({SCOPE_AGENTS_READ})),
            ApiToken(
                "operator",
                hash_token(WRITE_TOKEN),
                frozenset({SCOPE_AGENTS_READ, SCOPE_AGENTS_WRITE}),
            ),
            ApiToken("root", hash_token(ADMIN_TOKEN), frozenset({SCOPE_ADMIN})),
        ]
    )
    app = create_app(database=database, token_registry=registry, audit_log=audit_log)
    with TestClient(app) as client:
        yield client, audit_log
    database.dispose()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_is_unversioned_and_public(api_env: tuple[TestClient, AuditLog]) -> None:
    client, _ = api_env
    response = client.get("/health", headers={"X-Request-ID": "req-health-1"})
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-API-Version"] == "1"
    assert response.headers["X-Request-ID"] == "req-health-1"


def test_meta_requires_auth_and_returns_version(api_env: tuple[TestClient, AuditLog]) -> None:
    client, audit_log = api_env
    missing = client.get("/api/v1/meta")
    assert missing.status_code == 401
    assert missing.headers["WWW-Authenticate"] == "Bearer"
    body = missing.json()
    assert body["error"]["code"] == "unauthorized"
    assert body["request_id"].startswith("req-")

    invalid = client.get("/api/v1/meta", headers=_headers("wrong-secret-value"))
    assert invalid.status_code == 401
    assert "wrong-secret-value" not in audit_log.to_jsonl()

    ok = client.get("/api/v1/meta", headers=_headers(READ_TOKEN))
    assert ok.status_code == 200
    assert ok.json()["api_version"] == "1"
    assert ok.json()["actor_id"] == "reader"


def test_agent_scope_enforcement(api_env: tuple[TestClient, AuditLog]) -> None:
    client, audit_log = api_env
    denied = client.post(
        "/api/v1/agents",
        json={"name": "alpha", "description": "test"},
        headers=_headers(READ_TOKEN),
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"
    assert len(audit_log) == 1
    assert audit_log.events()[0].reason == "scope_missing:agents:write"

    allowed = client.post(
        "/api/v1/agents",
        json={"name": "alpha", "description": "test"},
        headers=_headers(ADMIN_TOKEN),
    )
    assert allowed.status_code == 201


def test_agent_crud_lifecycle_and_config_flow(api_env: tuple[TestClient, AuditLog]) -> None:
    client, _ = api_env
    created = client.post(
        "/api/v1/agents",
        json={"name": "worker-one", "description": "Initial"},
        headers=_headers(WRITE_TOKEN),
    )
    assert created.status_code == 201
    agent = created.json()
    agent_id = agent["agent_id"]
    assert agent["status"] == "disabled"
    assert agent["configuration"]["revision"] == 1

    duplicate = client.post(
        "/api/v1/agents",
        json={"name": "WORKER-ONE"},
        headers=_headers(WRITE_TOKEN),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "name_conflict"

    listing = client.get("/api/v1/agents?limit=10&offset=0", headers=_headers(READ_TOKEN))
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["agent_id"] == agent_id

    fetched = client.get(f"/api/v1/agents/{agent_id}", headers=_headers(READ_TOKEN))
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "worker-one"

    missing = client.get(f"/api/v1/agents/{uuid4()}", headers=_headers(READ_TOKEN))
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    empty_patch = client.patch(
        f"/api/v1/agents/{agent_id}",
        json={},
        headers=_headers(WRITE_TOKEN),
    )
    assert empty_patch.status_code == 400

    patched = client.patch(
        f"/api/v1/agents/{agent_id}",
        json={"description": "Updated"},
        headers=_headers(WRITE_TOKEN),
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "Updated"

    # Config get/put with optimistic concurrency
    cfg = client.get(f"/api/v1/agents/{agent_id}/config", headers=_headers(READ_TOKEN))
    assert cfg.status_code == 200
    assert cfg.json()["revision"] == 1

    updated_cfg = client.put(
        f"/api/v1/agents/{agent_id}/config",
        json={
            "expected_revision": 1,
            "document": {
                "execution_mode": "deterministic",
                "capabilities": ["search"],
                "permissions": [],
                "task_defaults": {},
            },
        },
        headers=_headers(WRITE_TOKEN),
    )
    assert updated_cfg.status_code == 200
    assert updated_cfg.json()["revision"] == 2
    assert updated_cfg.json()["document"]["capabilities"] == ["search"]

    stale = client.put(
        f"/api/v1/agents/{agent_id}/config",
        json={
            "expected_revision": 1,
            "document": {"execution_mode": "deterministic"},
        },
        headers=_headers(WRITE_TOKEN),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "revision_conflict"

    # Lifecycle transitions
    enabled = client.post(
        f"/api/v1/agents/{agent_id}/state",
        json={"action": "enable"},
        headers=_headers(WRITE_TOKEN),
    )
    assert enabled.status_code == 200
    assert enabled.json()["status"] == "enabled"

    bad_archive = client.post(
        f"/api/v1/agents/{agent_id}/state",
        json={"action": "archive"},
        headers=_headers(WRITE_TOKEN),
    )
    assert bad_archive.status_code == 409
    assert bad_archive.json()["error"]["code"] == "invalid_transition"

    stopped = client.post(
        f"/api/v1/agents/{agent_id}/state",
        json={"action": "stop"},
        headers=_headers(WRITE_TOKEN),
    )
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "disabled"
    assert stopped.json()["cancellation_requested"] is True

    archived = client.post(
        f"/api/v1/agents/{agent_id}/state",
        json={"action": "archive"},
        headers=_headers(WRITE_TOKEN),
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    read_only = client.put(
        f"/api/v1/agents/{agent_id}/config",
        json={
            "expected_revision": 2,
            "document": {"execution_mode": "deterministic"},
        },
        headers=_headers(WRITE_TOKEN),
    )
    assert read_only.status_code == 409
    assert read_only.json()["error"]["code"] == "agent_read_only"

    default_list = client.get("/api/v1/agents", headers=_headers(READ_TOKEN))
    assert default_list.json()["total"] == 0
    archived_list = client.get(
        "/api/v1/agents?include_archived=true&state=archived",
        headers=_headers(READ_TOKEN),
    )
    assert archived_list.json()["total"] == 1
