"""End-to-end tests for TaskWorkerLoop and Phase 01 real execution flow."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent.api.auth import SCOPE_ADMIN, ApiToken, TokenRegistry, hash_token
from agent.api.providers import OpenAICompatibleProviderManager
from agent.db.models import Base, Execution
from agent.db.session import Database
from agent.main import create_app
from agent.providers import ProviderRegistry
from agent.secrets import InMemorySecretStore, SecretRef
from agent.task_worker import TaskWorkerLoop


def _build_env(tmp_path, *, status_code: int = 200, body: bytes | None = None):
    db_path = tmp_path / "phase1.db"
    database = Database(f"sqlite:///{db_path}")
    Base.metadata.create_all(database.engine)

    store = InMemorySecretStore()
    registry = ProviderRegistry()
    calls: list[tuple[str, str, dict[str, str], bytes | None]] = []

    default_body = (
        b'{"id":"chatcmpl-worker-1","model":"claude-haiku-5.5",'
        b'"choices":[{"message":{"content":"Task completed!"},"finish_reason":"stop"}],'
        b'"usage":{"prompt_tokens":12,"completion_tokens":5}}'
    )

    def _transport(
        method: str,
        url: str,
        req_body: bytes | None,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> tuple[int, bytes]:
        _ = timeout_seconds
        calls.append((method, url, dict(headers), req_body))
        return status_code, (body if body is not None else default_body)

    manager = OpenAICompatibleProviderManager(
        provider_registry=registry,
        transport=_transport,
        database=database,
    )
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
        secret_store=store,
        provider_registry=registry,
        provider_manager=manager,
        enable_background_worker=False,
    )
    worker = TaskWorkerLoop(
        database=database,
        provider_manager=manager,
        secret_store=store,
    )
    return TestClient(app), database, store, worker, calls


def test_worker_executes_queued_task_end_to_end(tmp_path) -> None:
    client, database, store, worker, calls = _build_env(tmp_path)
    headers = {"Authorization": "Bearer admin-token"}
    raw_secret = "sk-worker-secret-999"

    # 1. Register provider
    assert (
        client.put(
            "/api/v1/providers/hima",
            json={
                "base_url": "https://freemodel.in/v1",
                "model": "claude-haiku-5.5",
                "api_key": raw_secret,
            },
            headers=headers,
        ).status_code
        == 200
    )

    # 2. Create agent, configure provider/model/system_prompt, enable
    agent_resp = client.post(
        "/api/v1/agents",
        json={"name": "worker-agent", "description": "Phase 1 test agent"},
        headers=headers,
    )
    assert agent_resp.status_code == 201
    agent_id = agent_resp.json()["agent_id"]
    rev = agent_resp.json()["configuration"]["revision"]

    cfg_resp = client.put(
        f"/api/v1/agents/{agent_id}/config",
        json={
            "expected_revision": rev,
            "document": {
                "execution_mode": "model_assisted",
                "model_provider": {
                    "provider": "hima",
                    "model": "claude-haiku-5.5",
                    "parameters": {},
                },
            },
        },
        headers=headers,
    )
    assert cfg_resp.status_code == 200
    assert (
        client.post(
            f"/api/v1/agents/{agent_id}/state",
            json={"action": "enable"},
            headers=headers,
        ).status_code
        == 200
    )

    # 3. Enqueue task
    task_resp = client.post(
        "/api/v1/tasks",
        json={
            "agent_id": agent_id,
            "task_type": "llm.prompt",
            "input_document": {"prompt": "Say done"},
        },
        headers=headers,
    )
    assert task_resp.status_code == 201
    task_id = task_resp.json()["task_id"]
    assert task_resp.json()["status"] == "queued"

    # 4. Run worker deterministically
    assert worker.process_one() is True
    assert worker.process_one() is False

    # 5. Verify completed task and output
    done_resp = client.get(f"/api/v1/tasks/{task_id}", headers=headers)
    assert done_resp.status_code == 200
    data = done_resp.json()
    assert data["status"] == "succeeded"
    assert data["output_document"]["text"] == "Task completed!"
    assert data["output_document"]["provider"] == "hima"
    assert data["output_document"]["model"] == "claude-haiku-5.5"
    assert data["output_document"]["usage"]["total"] == 17
    assert raw_secret not in done_resp.text
    assert store.exists(SecretRef("provider.hima.api_key"))
    assert calls[-1][0] == "POST"
    assert calls[-1][2]["Authorization"] == f"Bearer {raw_secret}"

    # 6. Verify execution row recorded
    with database.session_scope() as session:
        exec_rows = session.query(Execution).filter_by(task_id=task_id).all()
        assert len(exec_rows) == 1
        assert exec_rows[0].state == "succeeded"

    database.dispose()


def test_worker_marks_task_failed_on_missing_provider(tmp_path) -> None:
    client, database, _store, worker, _calls = _build_env(tmp_path)
    headers = {"Authorization": "Bearer admin-token"}

    agent_id = client.post(
        "/api/v1/agents",
        json={"name": "no-provider-agent", "description": ""},
        headers=headers,
    ).json()["agent_id"]
    client.post(
        f"/api/v1/agents/{agent_id}/state",
        json={"action": "enable"},
        headers=headers,
    )
    task_id = client.post(
        "/api/v1/tasks",
        json={
            "agent_id": agent_id,
            "task_type": "llm.prompt",
            "input_document": {"prompt": "Hello"},
        },
        headers=headers,
    ).json()["task_id"]

    assert worker.process_one() is True
    done = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()
    assert done["status"] == "failed"

    with database.session_scope() as session:
        exec_rows = session.query(Execution).filter_by(task_id=task_id).all()
        assert len(exec_rows) == 1
        assert exec_rows[0].state == "failed"
        assert exec_rows[0].error_document["code"] == "provider_missing"

    database.dispose()


def test_dashboard_contains_phase1_live_controls(tmp_path) -> None:
    client, database, _store, _worker, _calls = _build_env(tmp_path)
    html = client.get("/dashboard").text
    assert 'id="newAgentProvider"' in html
    assert 'id="newAgentSystemPrompt"' in html
    assert 'id="newTaskPrompt"' in html
    assert 'id="allTasksTableBody"' in html
    assert 'id="taskOutputModal"' in html
    database.dispose()
