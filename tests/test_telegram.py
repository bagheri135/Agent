"""Tests for Phase 05 Telegram Connector (SecretStore, digest, approvals, and rate limit)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient

from agent.api.auth import SCOPE_ADMIN, ApiToken, TokenRegistry, hash_token
from agent.audit import AuditEventType, AuditLog, AuditOutcome
from agent.main import create_app
from agent.plugins import ExtensionAPI
from agent.secrets import InMemorySecretStore
from agent.telegram_connector import (
    SECRET_BOT_TOKEN,
    TelegramConnectorPlugin,
    TelegramMessage,
    TelegramService,
)


class FakeTelegramTransport:
    """In-memory mock Bot API transport recording sends without network access."""

    def __init__(self, messages: list[TelegramMessage] | None = None) -> None:
        self.messages = list(messages or [])
        self.sent: list[tuple[str, str, str]] = []

    def fetch_updates(self, bot_token: str, *, limit: int = 50) -> list[TelegramMessage]:
        _ = bot_token, limit
        return list(self.messages)

    def send_message(self, bot_token: str, chat_id: str, text: str) -> dict[str, Any]:
        self.sent.append((bot_token, chat_id, text))
        return {"ok": True, "message_id": len(self.sent)}


def _build_client(
    *,
    messages: list[TelegramMessage] | None = None,
    max_sends_per_minute: int = 2,
) -> tuple[TestClient, FakeTelegramTransport, InMemorySecretStore, AuditLog]:
    transport = FakeTelegramTransport(messages=messages)
    store = InMemorySecretStore()
    audit_log = AuditLog()
    service = TelegramService(transport=transport, max_sends_per_minute=max_sends_per_minute)
    registry = TokenRegistry(
        [
            ApiToken(
                actor_id="admin",
                token_sha256=hash_token("admin-token"),
                scopes=frozenset({SCOPE_ADMIN}),
            )
        ]
    )
    app = create_app(
        database=None,
        token_registry=registry,
        audit_log=audit_log,
        secret_store=store,
    )
    app.state.telegram_service = service
    return TestClient(app), transport, store, audit_log


def test_telegram_plugin_manifest_and_registration() -> None:
    plugin = TelegramConnectorPlugin()
    assert plugin.manifest.plugin_id == "agent.telegram-connector"
    assert plugin.manifest.trusted is True
    assert "connector" in plugin.manifest.extension_types
    api = ExtensionAPI()
    plugin.register(api)
    connectors = api.list_extensions(extension_type="connector")
    assert any(c.name == "telegram" for c in connectors)


def test_telegram_secrets_digest_and_approval_flow() -> None:
    sample = [
        TelegramMessage("m1", "1001", "ali", "Hello report", datetime.now(UTC), "bot"),
        TelegramMessage("m2", "1001", "sara", "Need update", datetime.now(UTC), "bot"),
        TelegramMessage("m3", "9999", "stranger", "Ignored chat", datetime.now(UTC), "bot"),
    ]
    client, transport, store, audit_log = _build_client(messages=sample, max_sends_per_minute=1)
    headers = {"Authorization": "Bearer admin-token"}
    raw_token = "123456:TEST-TELEGRAM-TOKEN"

    # 1. Save config -> secret lives strictly in SecretStore and is NEVER returned
    cfg = client.put(
        "/api/v1/telegram/config",
        json={
            "bot_token": raw_token,
            "allowed_chat_ids": ["1001"],
            "digest_cadence": "daily",
        },
        headers=headers,
    )
    assert cfg.status_code == 200
    assert cfg.json()["has_bot_token"] is True
    assert raw_token not in cfg.text
    assert store.get(SECRET_BOT_TOKEN) == raw_token

    # 2. Fetch and digest filters to allowed_chat_ids ("1001")
    assert client.post("/api/v1/telegram/fetch", headers=headers).status_code == 200
    dig = client.get("/api/v1/telegram/digest", headers=headers)
    assert dig.status_code == 200
    assert dig.json()["total_messages"] == 2
    assert dig.json()["chats"] == {"1001": 2}

    # 3. Propose reply MUST NOT send until approved
    prop = client.post(
        "/api/v1/telegram/replies/propose",
        json={"chat_id": "1001", "text": "Here is your digest."},
        headers=headers,
    )
    assert prop.status_code == 201
    ap_id = prop.json()["approval_id"]
    assert transport.sent == []

    # 4. Approve sends exactly once
    ok = client.post(f"/api/v1/telegram/approvals/{ap_id}/approve", headers=headers)
    assert ok.status_code == 200
    assert ok.json()["status"] == "approved"
    assert len(transport.sent) == 1
    assert transport.sent[0] == (raw_token, "1001", "Here is your digest.")

    # 5. Disallowed chat_id blocked with 403 + DENIED audit
    bad_prop = client.post(
        "/api/v1/telegram/replies/propose",
        json={"chat_id": "9999", "text": "Unapproved target"},
        headers=headers,
    ).json()["approval_id"]
    denied = client.post(f"/api/v1/telegram/approvals/{bad_prop}/approve", headers=headers)
    assert denied.status_code == 403
    assert any(
        ev.event_type == AuditEventType.PERMISSION_DENIAL and ev.outcome == AuditOutcome.DENIED
        for ev in audit_log.events()
    )

    # 6. Second send within 1 minute hits rate limit (429)
    p2 = client.post(
        "/api/v1/telegram/replies/propose",
        json={"chat_id": "1001", "text": "Too fast"},
        headers=headers,
    ).json()["approval_id"]
    rl = client.post(f"/api/v1/telegram/approvals/{p2}/approve", headers=headers)
    assert rl.status_code == 429

    # 7. Reject never sends
    rej = client.post(f"/api/v1/telegram/approvals/{p2}/reject", headers=headers)
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"
    assert len(transport.sent) == 1
