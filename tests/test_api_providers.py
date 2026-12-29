"""Tests for OpenAI-compatible model provider API and dashboard UI form."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent.api.auth import (
    SCOPE_ADMIN,
    SCOPE_AGENTS_READ,
    ApiToken,
    TokenRegistry,
    hash_token,
)
from agent.api.providers import OpenAICompatibleProviderManager
from agent.main import create_app
from agent.providers import ProviderRegistry
from agent.secrets import (
    InMemorySecretStore,
    SecretRef,
    SecretStoreUnavailableError,
)


def _build_client(
    *,
    secret_store: InMemorySecretStore | None = None,
    transport_calls: list[tuple[str, str, dict[str, str]]] | None = None,
    health_status: int = 200,
) -> tuple[TestClient, InMemorySecretStore, ProviderRegistry]:
    store = secret_store if secret_store is not None else InMemorySecretStore()
    registry = ProviderRegistry()

    def _fake_transport(
        method: str,
        url: str,
        body: bytes | None,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> tuple[int, bytes]:
        _ = (body, timeout_seconds)
        if transport_calls is not None:
            transport_calls.append((method, url, dict(headers)))
        return health_status, b'{"data": []}'

    manager = OpenAICompatibleProviderManager(
        provider_registry=registry,
        transport=_fake_transport,
    )
    tokens = TokenRegistry(
        [
            ApiToken(
                actor_id="admin",
                token_sha256=hash_token("admin-token"),
                scopes=frozenset({SCOPE_ADMIN}),
            ),
            ApiToken(
                actor_id="reader",
                token_sha256=hash_token("reader-token"),
                scopes=frozenset({SCOPE_AGENTS_READ}),
            ),
        ]
    )
    app = create_app(
        token_registry=tokens,
        secret_store=store,
        provider_registry=registry,
        provider_manager=manager,
    )
    return TestClient(app), store, registry


def test_provider_api_requires_auth_and_scope() -> None:
    client, _, _ = _build_client()
    assert client.get("/api/v1/providers").status_code == 401
    assert (
        client.put(
            "/api/v1/providers/local-llm",
            json={"base_url": "http://localhost:8000/v1", "model": "llama3"},
            headers={"Authorization": "Bearer reader-token"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/providers",
            headers={"Authorization": "Bearer reader-token"},
        ).status_code
        == 200
    )


def test_provider_crud_stores_secret_and_never_returns_raw_key() -> None:
    transport_calls: list[tuple[str, str, dict[str, str]]] = []
    client, store, registry = _build_client(transport_calls=transport_calls, health_status=200)
    headers = {"Authorization": "Bearer admin-token"}
    raw_secret = "sk-test-super-secret-value-123456"

    put_resp = client.put(
        "/api/v1/providers/local-llm",
        json={
            "base_url": "http://localhost:8000/v1/",
            "model": "gpt-4o-mini",
            "api_key": raw_secret,
        },
        headers=headers,
    )
    assert put_resp.status_code == 200
    body = put_resp.json()
    assert body["name"] == "local-llm"
    assert body["base_url"] == "http://localhost:8000/v1"
    assert body["has_api_key"] is True
    assert "api_key" not in body
    assert raw_secret not in put_resp.text
    assert store.get(SecretRef("provider.local-llm.api_key")) == raw_secret
    assert "local-llm" in registry.list_names()

    # Update without api_key keeps existing secret
    update_resp = client.put(
        "/api/v1/providers/local-llm",
        json={
            "base_url": "http://localhost:8000/v1",
            "model": "llama3.2",
        },
        headers=headers,
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["model"] == "llama3.2"
    assert update_resp.json()["has_api_key"] is True
    assert store.get(SecretRef("provider.local-llm.api_key")) == raw_secret

    # List does not expose raw key
    list_resp = client.get("/api/v1/providers", headers=headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1
    assert raw_secret not in list_resp.text

    # Test connection invokes health_check with Bearer key
    test_resp = client.post("/api/v1/providers/local-llm/test", headers=headers)
    assert test_resp.status_code == 200
    assert test_resp.json()["healthy"] is True
    assert test_resp.json()["status"] == "ok"
    assert raw_secret not in test_resp.text
    assert len(transport_calls) == 1
    method, url, sent_headers = transport_calls[0]
    assert method == "GET"
    assert url == "http://localhost:8000/v1/models"
    assert sent_headers["Authorization"] == f"Bearer {raw_secret}"

    # Delete removes record and secret
    del_resp = client.delete("/api/v1/providers/local-llm", headers=headers)
    assert del_resp.status_code == 204
    assert not store.exists(SecretRef("provider.local-llm.api_key"))
    assert client.get("/api/v1/providers", headers=headers).json()["total"] == 0


def test_provider_validation_rejects_bad_url_and_embedded_creds() -> None:
    client, _, _ = _build_client()
    headers = {"Authorization": "Bearer admin-token"}
    resp = client.put(
        "/api/v1/providers/bad",
        json={"base_url": "ftp://localhost:8000/v1", "model": "m"},
        headers=headers,
    )
    assert resp.status_code == 422

    bad_url = "http://" + "user:pass" + "@localhost:8000/v1"
    resp2 = client.put(
        "/api/v1/providers/bad",
        json={"base_url": bad_url, "model": "m"},
        headers=headers,
    )
    assert resp2.status_code == 422


def test_provider_api_fails_closed_when_secret_store_unavailable() -> None:
    class _UnavailableStore(InMemorySecretStore):
        def set(self, ref: SecretRef, value: str) -> None:
            raise SecretStoreUnavailableError("locked")

    client, _, _ = _build_client(secret_store=_UnavailableStore())
    resp = client.put(
        "/api/v1/providers/local-llm",
        json={
            "base_url": "http://localhost:8000/v1",
            "model": "llama3",
            "api_key": "sk-12345",
        },
        headers={"Authorization": "Bearer admin-token"},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "secret_store_unavailable"


def test_dashboard_contains_provider_form() -> None:
    client, _, _ = _build_client()
    html = client.get("/dashboard").text
    assert 'id="providerForm"' in html
    assert 'id="providerNameInput"' in html
    assert 'id="providerBaseUrlInput"' in html
    assert 'id="providerModelInput"' in html
    assert 'id="providerApiKeyInput" type="password"' in html
    assert 'id="testProviderBtn"' in html
    assert 'id="chatForm"' in html
    assert 'id="chatProviderSelect"' in html
    assert 'id="chatPromptInput"' in html


def test_provider_chat_endpoint_returns_real_response() -> None:
    store = InMemorySecretStore()
    registry = ProviderRegistry()
    calls: list[tuple[str, str, dict[str, str], bytes | None]] = []

    def _chat_transport(
        method: str,
        url: str,
        body: bytes | None,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> tuple[int, bytes]:
        _ = timeout_seconds
        calls.append((method, url, dict(headers), body))
        return (
            200,
            (
                b'{"id":"chatcmpl-1","model":"claude-haiku-5.5",'
                b'"choices":[{"message":{"content":"Salam!"},"finish_reason":"stop"}],'
                b'"usage":{"prompt_tokens":10,"completion_tokens":4}}'
            ),
        )

    manager = OpenAICompatibleProviderManager(
        provider_registry=registry,
        transport=_chat_transport,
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
        token_registry=tokens,
        secret_store=store,
        provider_registry=registry,
        provider_manager=manager,
    )
    client = TestClient(app)
    headers = {"Authorization": "Bearer admin-token"}
    raw_secret = "sk-chat-secret-777"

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

    resp = client.post(
        "/api/v1/providers/hima/chat",
        json={"prompt": "Hello", "system_prompt": "Be concise"},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider"] == "hima"
    assert data["model"] == "claude-haiku-5.5"
    assert data["text"] == "Salam!"
    assert data["total_tokens"] == 14
    assert raw_secret not in resp.text
    assert calls[-1][0] == "POST"
    assert calls[-1][1] == "https://freemodel.in/v1/chat/completions"
    assert calls[-1][2]["Authorization"] == f"Bearer {raw_secret}"


def test_provider_metadata_persists_across_restart(tmp_path) -> None:
    from agent.db.models import Base
    from agent.db.session import Database

    db_path = tmp_path / "providers.db"
    database = Database(f"sqlite:///{db_path}")
    Base.metadata.create_all(database.engine)

    store = InMemorySecretStore()
    raw_secret = "sk-persist-secret-987654"
    transport_calls: list[tuple[str, str, dict[str, str]]] = []

    def _fake_transport(
        method: str,
        url: str,
        body: bytes | None,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> tuple[int, bytes]:
        _ = (body, timeout_seconds)
        transport_calls.append((method, url, dict(headers)))
        return 200, b'{"data": []}'

    tokens = TokenRegistry(
        [
            ApiToken(
                actor_id="admin",
                token_sha256=hash_token("admin-token"),
                scopes=frozenset({SCOPE_ADMIN}),
            ),
        ]
    )
    headers = {"Authorization": "Bearer admin-token"}

    # App instance 1: create provider
    app1 = create_app(
        database=database,
        token_registry=tokens,
        secret_store=store,
        provider_registry=ProviderRegistry(),
        provider_manager=OpenAICompatibleProviderManager(
            database=database,
            provider_registry=ProviderRegistry(),
            transport=_fake_transport,
        ),
    )
    client1 = TestClient(app1)
    put_resp = client1.put(
        "/api/v1/providers/persisted-llm",
        json={
            "base_url": "http://localhost:8080/v1",
            "model": "qwen2.5",
            "api_key": raw_secret,
            "is_local": True,
        },
        headers=headers,
    )
    assert put_resp.status_code == 200
    assert raw_secret not in put_resp.text

    # App instance 2 (simulating server restart): same DB and SecretStore, fresh manager
    app2 = create_app(
        database=database,
        token_registry=tokens,
        secret_store=store,
        provider_registry=ProviderRegistry(),
        provider_manager=OpenAICompatibleProviderManager(
            database=database,
            provider_registry=ProviderRegistry(),
            transport=_fake_transport,
        ),
    )
    client2 = TestClient(app2)

    list_resp = client2.get("/api/v1/providers", headers=headers)
    assert list_resp.status_code == 200
    data = list_resp.json()
    assert data["total"] == 1
    item = data["items"][0]
    assert item["name"] == "persisted-llm"
    assert item["base_url"] == "http://localhost:8080/v1"
    assert item["model"] == "qwen2.5"
    assert item["is_local"] is True
    assert item["has_api_key"] is True
    assert item["secret_ref"] == "provider.persisted-llm.api_key"
    assert raw_secret not in list_resp.text

    test_resp = client2.post("/api/v1/providers/persisted-llm/test", headers=headers)
    assert test_resp.status_code == 200
    assert test_resp.json()["healthy"] is True
    assert transport_calls[-1][2]["Authorization"] == f"Bearer {raw_secret}"

    del_resp = client2.delete("/api/v1/providers/persisted-llm", headers=headers)
    assert del_resp.status_code == 204
    assert client2.get("/api/v1/providers", headers=headers).json()["total"] == 0
    assert not store.exists(SecretRef("provider.persisted-llm.api_key"))

    database.dispose()
