"""Tests for the Phase 03 windows-control plugin using mocked OS side effects."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from agent.api.auth import SCOPE_ADMIN, ApiToken, TokenRegistry, hash_token
from agent.audit import AuditEventType, AuditLog, AuditOutcome
from agent.main import create_app
from agent.plugins import ExtensionAPI, ExtensionRegistry
from agent.windows_control import WindowsControlPlugin, WindowsControlService


class FakeSystemExecutor:
    """In-memory mock executor recording calls without touching Windows."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def set_volume(self, percent: int) -> dict[str, Any]:
        self.calls.append(("set_volume", percent))
        return {"level": percent, "backend": "mock"}

    def adjust_volume(self, delta: int) -> dict[str, Any]:
        self.calls.append(("adjust_volume", delta))
        return {"delta": delta, "backend": "mock"}

    def set_mute(self, muted: bool) -> dict[str, Any]:
        self.calls.append(("set_mute", muted))
        return {"muted": muted, "backend": "mock"}

    def power_action(self, action: str) -> dict[str, Any]:
        self.calls.append(("power_action", action))
        return {"action": action, "executed": True, "backend": "mock"}

    def launch_app(self, executable: str) -> dict[str, Any]:
        self.calls.append(("launch_app", executable))
        return {"executable": executable, "launched": True, "backend": "mock"}


def _build_client() -> tuple[TestClient, FakeSystemExecutor, AuditLog]:
    executor = FakeSystemExecutor()
    audit_log = AuditLog()
    service = WindowsControlService(executor=executor)
    registry = TokenRegistry(
        [
            ApiToken(
                actor_id="admin",
                token_sha256=hash_token("admin-token"),
                scopes=frozenset({SCOPE_ADMIN}),
            )
        ]
    )
    app = create_app(database=None, token_registry=registry, audit_log=audit_log)
    app.state.windows_control_service = service
    return TestClient(app), executor, audit_log


def test_windows_control_plugin_manifest_and_registration() -> None:
    plugin = WindowsControlPlugin()
    m = plugin.manifest
    assert m.plugin_id == "agent.windows-control"
    assert m.trusted is True
    assert {"system.volume", "system.power", "system.apps"} == set(m.requested_permissions)

    ext_registry = ExtensionRegistry()
    api = ExtensionAPI(ext_registry, allowed_plugin_id=m.plugin_id)
    plugin.register(api)
    tools = ext_registry.list_by_type("tool")
    assert {"windows_volume", "windows_power", "windows_app_launch"}.issubset(
        {t.name for t in tools}
    )


def test_volume_and_permission_toggle_with_audit() -> None:
    client, executor, audit_log = _build_client()
    headers = {"Authorization": "Bearer admin-token"}

    assert (
        client.post(
            "/api/v1/system/volume",
            json={"action": "set", "value": 45},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.post("/api/v1/system/volume", json={"action": "mute"}, headers=headers).status_code
        == 200
    )
    assert ("set_volume", 45) in executor.calls
    assert ("set_mute", True) in executor.calls

    # Disable system.volume -> blocked with 403 and audited as DENIED
    assert (
        client.put(
            "/api/v1/system/permissions/system.volume",
            json={"enabled": False},
            headers=headers,
        ).status_code
        == 200
    )
    denied = client.post(
        "/api/v1/system/volume",
        json={"action": "set", "value": 10},
        headers=headers,
    )
    assert denied.status_code == 403
    assert any(
        ev.event_type == AuditEventType.PERMISSION_DENIAL and ev.outcome == AuditOutcome.DENIED
        for ev in audit_log.events()
    )


def test_power_actions_fail_closed_and_require_explicit_approval() -> None:
    client, executor, audit_log = _build_client()
    headers = {"Authorization": "Bearer admin-token"}

    # Default system.power is False -> propose denied
    denied = client.post(
        "/api/v1/system/power/propose",
        json={"action": "lock"},
        headers=headers,
    )
    assert denied.status_code == 403
    assert not any(c[0] == "power_action" for c in executor.calls)

    # Enable system.power, propose shutdown -> MUST NOT execute yet
    assert (
        client.put(
            "/api/v1/system/permissions/system.power",
            json={"enabled": True},
            headers=headers,
        ).status_code
        == 200
    )
    prop = client.post(
        "/api/v1/system/power/propose",
        json={"action": "shutdown"},
        headers=headers,
    )
    assert prop.status_code == 201
    ap_id = prop.json()["approval_id"]
    assert prop.json()["status"] == "pending"
    assert not any(c[0] == "power_action" for c in executor.calls)

    # Reject does not execute
    rej = client.post(f"/api/v1/system/power/approvals/{ap_id}/reject", headers=headers)
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"
    assert not any(c[0] == "power_action" for c in executor.calls)

    # Propose lock and explicitly approve -> executes mocked power_action("lock")
    prop2 = client.post(
        "/api/v1/system/power/propose",
        json={"action": "lock"},
        headers=headers,
    )
    assert prop2.status_code == 201
    ap2_id = prop2.json()["approval_id"]
    ok = client.post(f"/api/v1/system/power/approvals/{ap2_id}/approve", headers=headers)
    assert ok.status_code == 200
    assert ok.json()["status"] == "approved"
    assert ("power_action", "lock") in executor.calls
    assert any(
        ev.event_type == AuditEventType.APPROVAL_DECISION and ev.outcome == AuditOutcome.ALLOWED
        for ev in audit_log.events()
    )


def test_app_allowlist_blocks_arbitrary_executables() -> None:
    client, executor, audit_log = _build_client()
    headers = {"Authorization": "Bearer admin-token"}

    ok = client.post(
        "/api/v1/system/apps/launch",
        json={"app_id": "notepad"},
        headers=headers,
    )
    assert ok.status_code == 200
    assert ("launch_app", "notepad.exe") in executor.calls

    blocked = client.post(
        "/api/v1/system/apps/launch",
        json={"app_id": "powershell.exe"},
        headers=headers,
    )
    assert blocked.status_code == 403
    assert any(
        ev.event_type == AuditEventType.SECURITY_VIOLATION and ev.outcome == AuditOutcome.DENIED
        for ev in audit_log.events()
    )
