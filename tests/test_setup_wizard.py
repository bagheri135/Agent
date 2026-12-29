"""Tests for first-run graphical setup wizard API and dashboard controls."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent.api.auth import TokenRegistry
from agent.api.providers import OpenAICompatibleProviderManager
from agent.db.models import Base
from agent.db.session import Database
from agent.main import create_app
from agent.providers import ProviderRegistry
from agent.secrets import InMemorySecretStore, SecretRef


def _build_unconfigured_client(tmp_path):
    db_path = tmp_path / "setup.db"
    database = Database(f"sqlite:///{db_path}")
    Base.metadata.create_all(database.engine)

    store = InMemorySecretStore()
    registry = ProviderRegistry()
    manager = OpenAICompatibleProviderManager(
        provider_registry=registry,
        database=database,
    )
    app = create_app(
        database=database,
        token_registry=TokenRegistry(),
        secret_store=store,
        provider_registry=registry,
        provider_manager=manager,
        setup_env_path=tmp_path / ".env",
        enable_background_worker=False,
    )
    return TestClient(app), database, store, tmp_path / ".env"


def test_first_run_setup_lifecycle_and_fail_closed_repeat(tmp_path) -> None:
    client, database, store, env_path = _build_unconfigured_client(tmp_path)

    # 1. Initially unconfigured
    status_resp = client.get("/api/v1/setup/status")
    assert status_resp.status_code == 200
    assert status_resp.json() == {
        "configured": False,
        "has_admin_token": False,
        "has_provider": False,
        "provider_count": 0,
    }

    # 2. Initialize with generated token and first provider
    raw_secret = "sk-setup-secret-555"
    init_resp = client.post(
        "/api/v1/setup/initialize",
        json={
            "provider": {
                "name": "openrouter",
                "base_url": "https://openrouter.ai/api/v1",
                "model": "meta-llama/llama-3.3-70b-instruct:free",
                "api_key": raw_secret,
            }
        },
    )
    assert init_resp.status_code == 200
    data = init_resp.json()
    assert data["configured"] is True
    token = data["admin_token"]
    assert isinstance(token, str) and len(token) >= 16
    assert data["provider"]["name"] == "openrouter"
    assert data["provider"]["has_api_key"] is True
    assert raw_secret not in init_resp.text
    assert store.get(SecretRef("provider.openrouter.api_key")) == raw_secret
    assert env_path.exists()
    assert f"AGENT_ADMIN_TOKEN={token}" in env_path.read_text(encoding="utf-8")

    # 3. Newly issued admin token works immediately without restart
    providers_resp = client.get(
        "/api/v1/providers",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert providers_resp.status_code == 200
    assert providers_resp.json()["total"] == 1

    # 4. Calling initialize again fails closed with 409
    repeat_resp = client.post("/api/v1/setup/initialize", json={})
    assert repeat_resp.status_code == 409
    assert repeat_resp.json()["error"]["code"] == "setup_already_completed"

    database.dispose()


def test_dashboard_contains_setup_wizard_and_open_source_presets(tmp_path) -> None:
    client, database, _store, _env = _build_unconfigured_client(tmp_path)
    html = client.get("/dashboard").text
    assert 'id="setupWizardModal"' in html
    assert 'id="providerPresetSelect"' in html
    database.dispose()
