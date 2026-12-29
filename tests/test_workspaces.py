"""Tests for Phase 02 Workspaces, safe file tools, path confinement, and diff approvals."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent.api.auth import SCOPE_ADMIN, ApiToken, TokenRegistry, hash_token
from agent.db.models import Base
from agent.db.session import Database
from agent.main import create_app


def _build_client(tmp_path):
    db_path = tmp_path / "ws.db"
    database = Database(f"sqlite:///{db_path}")
    Base.metadata.create_all(database.engine)
    tokens = TokenRegistry(
        [
            ApiToken(
                actor_id="admin",
                token_sha256=hash_token("admin-token"),
                scopes=frozenset({SCOPE_ADMIN}),
            ),
        ]
    )
    app = create_app(
        database=database,
        token_registry=tokens,
        enable_background_worker=False,
    )
    return TestClient(app), database


def test_workspace_tools_security_and_diff_approval_flow(tmp_path) -> None:
    client, database = _build_client(tmp_path)
    headers = {"Authorization": "Bearer admin-token"}

    project_dir = tmp_path / "my_project"
    project_dir.mkdir()
    (project_dir / "hello.py").write_text("print('old')\n", encoding="utf-8")
    (project_dir / ".env").write_text("SECRET=TOPSECRET\n", encoding="utf-8")

    # 1. Register workspace
    ws_resp = client.post(
        "/api/v1/workspaces",
        json={"name": "my-project", "root_path": str(project_dir)},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["workspace_id"]

    # 2. List files hides .env
    list_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/list",
        json={},
        headers=headers,
    )
    assert list_resp.status_code == 200
    paths = [item["path"] for item in list_resp.json()["items"]]
    assert "hello.py" in paths
    assert ".env" not in paths

    # 3. Read allowed file works; sensitive file & traversal blocked
    read_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/read",
        json={"path": "hello.py"},
        headers=headers,
    )
    assert read_resp.status_code == 200
    assert "print('old')" in read_resp.json()["content"]

    assert (
        client.post(
            f"/api/v1/workspaces/{ws_id}/read",
            json={"path": ".env"},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/workspaces/{ws_id}/read",
            json={"path": "../outside.txt"},
            headers=headers,
        ).status_code
        == 403
    )

    # 4. Search files finds literal match
    search_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/search",
        json={"query": "old"},
        headers=headers,
    )
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] == 1
    assert search_resp.json()["matches"][0]["path"] == "hello.py"

    # 5. Propose write generates unified diff and does NOT modify disk yet
    prop_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/propose-write",
        json={"path": "hello.py", "content": "print('new')\n"},
        headers=headers,
    )
    assert prop_resp.status_code == 201
    prop = prop_resp.json()
    assert prop["status"] == "pending"
    assert "-print('old')" in prop["diff"]
    assert "+print('new')" in prop["diff"]
    assert (project_dir / "hello.py").read_text(encoding="utf-8") == "print('old')\n"

    # 6. Approve applies edit and creates .agent.bak backup
    appr_resp = client.post(
        f"/api/v1/workspaces/approvals/{prop['approval_id']}/approve",
        headers=headers,
    )
    assert appr_resp.status_code == 200
    assert appr_resp.json()["status"] == "approved"
    assert (project_dir / "hello.py").read_text(encoding="utf-8") == "print('new')\n"
    assert (project_dir / "hello.py.agent.bak").read_text(encoding="utf-8") == "print('old')\n"

    # 7. Reject leaves file untouched
    prop2 = client.post(
        f"/api/v1/workspaces/{ws_id}/propose-write",
        json={"path": "hello.py", "content": "print('bad')\n"},
        headers=headers,
    ).json()
    rej_resp = client.post(
        f"/api/v1/workspaces/approvals/{prop2['approval_id']}/reject",
        headers=headers,
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == "rejected"
    assert (project_dir / "hello.py").read_text(encoding="utf-8") == "print('new')\n"

    # 8. Delete workspace registration does not remove project files
    assert client.delete(f"/api/v1/workspaces/{ws_id}", headers=headers).status_code == 204
    assert (project_dir / "hello.py").exists()

    database.dispose()
