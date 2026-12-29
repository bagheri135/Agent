"""Official windows-control plugin: safe volume, power approvals, and allowlisted app launcher."""

from __future__ import annotations

import ctypes
import subprocess
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import uuid4

from agent.audit import AuditEventType, AuditLog, AuditOutcome
from agent.plugin_sdk import create_manifest
from agent.plugins import ExtensionAPI, PluginManifest

PowerAction = Literal["lock", "sleep", "restart", "shutdown"]
SystemPermission = Literal["system.volume", "system.power", "system.apps"]

SYSTEM_PERMISSIONS: tuple[SystemPermission, ...] = (
    "system.volume",
    "system.power",
    "system.apps",
)

# Strict allowlist of safe GUI applications mapped to their Windows launch target.
DEFAULT_APP_ALLOWLIST: dict[str, dict[str, str]] = {
    "notepad": {"label": "Notepad", "executable": "notepad.exe"},
    "calc": {"label": "Calculator", "executable": "calc.exe"},
    "explorer": {"label": "File Explorer", "executable": "explorer.exe"},
    "mspaint": {"label": "Paint", "executable": "mspaint.exe"},
    "snipping_tool": {"label": "Snipping Tool", "executable": "SnippingTool.exe"},
}

ALLOWED_POWER_ACTIONS: frozenset[str] = frozenset({"lock", "sleep", "restart", "shutdown"})


class WindowsControlError(ValueError):
    """Base error for invalid or denied windows-control operations."""


class SystemPermissionDeniedError(WindowsControlError):
    """Raised when the required permission toggle is disabled."""


class AppNotAllowedError(WindowsControlError):
    """Raised when attempting to launch an application outside the allowlist."""


class SystemExecutor(Protocol):
    """Platform abstraction so unit tests can mock all OS-level side effects."""

    def set_volume(self, percent: int) -> dict[str, Any]: ...

    def adjust_volume(self, delta: int) -> dict[str, Any]: ...

    def set_mute(self, muted: bool) -> dict[str, Any]: ...

    def power_action(self, action: PowerAction) -> dict[str, Any]: ...

    def launch_app(self, executable: str) -> dict[str, Any]: ...


class WindowsSystemExecutor:
    """Best-effort native Windows executor using pycaw/WinAPI when available."""

    def _get_pycaw_volume(self) -> Any | None:
        try:
            from ctypes import POINTER, cast

            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            return cast(interface, POINTER(IAudioEndpointVolume))
        except Exception:
            return None

    def set_volume(self, percent: int) -> dict[str, Any]:
        vol = self._get_pycaw_volume()
        if vol is not None:
            vol.SetMasterVolumeLevelScalar(percent / 100.0, None)
            return {"level": percent, "backend": "pycaw"}
        return {"level": percent, "backend": "unavailable", "note": "Install pycaw on Windows."}

    def adjust_volume(self, delta: int) -> dict[str, Any]:
        vol = self._get_pycaw_volume()
        if vol is not None:
            current = round(vol.GetMasterVolumeLevelScalar() * 100)
            target = max(0, min(100, current + delta))
            vol.SetMasterVolumeLevelScalar(target / 100.0, None)
            return {"level": target, "delta": delta, "backend": "pycaw"}
        return {"delta": delta, "backend": "unavailable", "note": "Install pycaw on Windows."}

    def set_mute(self, muted: bool) -> dict[str, Any]:
        vol = self._get_pycaw_volume()
        if vol is not None:
            vol.SetMute(1 if muted else 0, None)
            return {"muted": muted, "backend": "pycaw"}
        return {"muted": muted, "backend": "unavailable", "note": "Install pycaw on Windows."}

    def power_action(self, action: PowerAction) -> dict[str, Any]:
        if action == "lock":
            ctypes.windll.user32.LockWorkStation()
            return {"action": "lock", "executed": True}
        if action == "sleep":
            ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
            return {"action": "sleep", "executed": True}
        if action == "restart":
            subprocess.Popen(["shutdown", "/r", "/t", "5"])
            return {"action": "restart", "executed": True, "delay_seconds": 5}
        if action == "shutdown":
            subprocess.Popen(["shutdown", "/s", "/t", "5"])
            return {"action": "shutdown", "executed": True, "delay_seconds": 5}
        raise WindowsControlError(f"Unsupported power action: {action}")

    def launch_app(self, executable: str) -> dict[str, Any]:
        subprocess.Popen([executable], shell=False)
        return {"executable": executable, "launched": True}


@dataclass(slots=True)
class PendingPowerApproval:
    """Explicit human confirmation record for Lock / Sleep / Restart / Shutdown."""

    approval_id: str
    action: PowerAction
    requested_by: str
    status: Literal["pending", "approved", "rejected"]
    created_at: datetime
    decided_at: datetime | None = None
    result: dict[str, Any] = field(default_factory=dict)


class WindowsControlService:
    """Thread-safe controller enforcing permission toggles, allowlist, approvals, and audit."""

    def __init__(
        self,
        *,
        executor: SystemExecutor | None = None,
        allowlist: Mapping[str, Mapping[str, str]] | None = None,
    ) -> None:
        self._executor: SystemExecutor = executor or WindowsSystemExecutor()
        self._lock = threading.Lock()
        # system.power defaults to False (fail-closed) until explicitly enabled by the user.
        self._permissions: dict[str, bool] = {
            "system.volume": True,
            "system.power": False,
            "system.apps": True,
        }
        source = allowlist if allowlist is not None else DEFAULT_APP_ALLOWLIST
        self._allowlist: dict[str, dict[str, str]] = {
            k.strip().lower(): {"label": v["label"], "executable": v["executable"]}
            for k, v in source.items()
        }
        self._power_approvals: dict[str, PendingPowerApproval] = {}

    def _audit(
        self,
        audit_log: AuditLog | None,
        *,
        event_type: AuditEventType,
        actor_id: str,
        action: str,
        outcome: AuditOutcome,
        resource: str,
        reason: str,
    ) -> None:
        if audit_log is None:
            return
        try:
            audit_log.append(
                event_type=event_type,
                occurred_at=datetime.now(UTC),
                actor_id=actor_id,
                action=action,
                outcome=outcome,
                resource=resource,
                reason=reason or action,
            )
        except Exception:
            return

    def get_permissions(self) -> dict[str, bool]:
        with self._lock:
            return dict(self._permissions)

    def set_permission(
        self,
        perm: str,
        enabled: bool,
        *,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> dict[str, bool]:
        if perm not in SYSTEM_PERMISSIONS:
            raise WindowsControlError(f"Unknown system permission: {perm}")
        with self._lock:
            self._permissions[perm] = bool(enabled)
            snapshot = dict(self._permissions)
        self._audit(
            audit_log,
            event_type=(
                AuditEventType.PERMISSION_GRANT if enabled else AuditEventType.PERMISSION_DENIAL
            ),
            actor_id=actor_id,
            action=f"system.permission.{'enable' if enabled else 'disable'}",
            outcome=AuditOutcome.ALLOWED if enabled else AuditOutcome.DENIED,
            resource=perm,
            reason=f"Permission {perm} set to {bool(enabled)}",
        )
        return snapshot

    def _require_permission(
        self,
        perm: SystemPermission,
        *,
        actor_id: str,
        action: str,
        resource: str,
        audit_log: AuditLog | None,
    ) -> None:
        with self._lock:
            allowed = self._permissions.get(perm, False)
        if not allowed:
            self._audit(
                audit_log,
                event_type=AuditEventType.PERMISSION_DENIAL,
                actor_id=actor_id,
                action=action,
                outcome=AuditOutcome.DENIED,
                resource=resource,
                reason=f"Permission '{perm}' is disabled.",
            )
            raise SystemPermissionDeniedError(f"Permission '{perm}' is currently disabled.")

    def list_apps(self) -> list[dict[str, str]]:
        with self._lock:
            return [
                {"app_id": app_id, "label": info["label"], "executable": info["executable"]}
                for app_id, info in sorted(self._allowlist.items())
            ]

    def volume(
        self,
        *,
        action: Literal["set", "adjust", "mute", "unmute"],
        value: int | None = None,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> dict[str, Any]:
        self._require_permission(
            "system.volume",
            actor_id=actor_id,
            action=f"system.volume.{action}",
            resource="windows.audio",
            audit_log=audit_log,
        )
        if action == "set":
            if value is None or not (0 <= value <= 100):
                raise WindowsControlError("Volume level must be between 0 and 100.")
            result = self._executor.set_volume(value)
        elif action == "adjust":
            if value is None or not (-100 <= value <= 100):
                raise WindowsControlError("Volume delta must be between -100 and 100.")
            result = self._executor.adjust_volume(value)
        elif action == "mute":
            result = self._executor.set_mute(True)
        elif action == "unmute":
            result = self._executor.set_mute(False)
        else:
            raise WindowsControlError(f"Unsupported volume action: {action}")

        self._audit(
            audit_log,
            event_type=AuditEventType.TOOL_INVOCATION,
            actor_id=actor_id,
            action=f"system.volume.{action}",
            outcome=AuditOutcome.ALLOWED,
            resource="windows.audio",
            reason=f"Executed volume {action} ({value})",
        )
        return result

    def launch_app(
        self,
        app_id: str,
        *,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> dict[str, Any]:
        key = app_id.strip().lower()
        self._require_permission(
            "system.apps",
            actor_id=actor_id,
            action="system.app.launch",
            resource=key or "unknown",
            audit_log=audit_log,
        )
        with self._lock:
            entry = self._allowlist.get(key)
        if entry is None:
            self._audit(
                audit_log,
                event_type=AuditEventType.SECURITY_VIOLATION,
                actor_id=actor_id,
                action="system.app.launch",
                outcome=AuditOutcome.DENIED,
                resource=key or "unknown",
                reason="Application is not in the allowlist.",
            )
            raise AppNotAllowedError(f"Application '{app_id}' is not in the allowlist.")
        result = self._executor.launch_app(entry["executable"])
        self._audit(
            audit_log,
            event_type=AuditEventType.TOOL_INVOCATION,
            actor_id=actor_id,
            action="system.app.launch",
            outcome=AuditOutcome.ALLOWED,
            resource=key,
            reason=f"Launched allowlisted app {entry['label']}",
        )
        return {"app_id": key, "label": entry["label"], **result}

    def propose_power_action(
        self,
        action: PowerAction,
        *,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> PendingPowerApproval:
        if action not in ALLOWED_POWER_ACTIONS:
            raise WindowsControlError(f"Unsupported power action: {action}")
        self._require_permission(
            "system.power",
            actor_id=actor_id,
            action=f"system.power.{action}",
            resource=f"windows.power.{action}",
            audit_log=audit_log,
        )
        item = PendingPowerApproval(
            approval_id=str(uuid4()),
            action=action,
            requested_by=actor_id,
            status="pending",
            created_at=datetime.now(UTC),
        )
        with self._lock:
            self._power_approvals[item.approval_id] = item
        self._audit(
            audit_log,
            event_type=AuditEventType.APPROVAL_REQUEST,
            actor_id=actor_id,
            action=f"system.power.propose.{action}",
            outcome=AuditOutcome.ALLOWED,
            resource=f"windows.power.{action}",
            reason=f"Queued power action '{action}' for explicit confirmation.",
        )
        return item

    def list_power_approvals(self) -> list[PendingPowerApproval]:
        with self._lock:
            return sorted(self._power_approvals.values(), key=lambda x: x.created_at, reverse=True)

    def approve_power_action(
        self,
        approval_id: str,
        *,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> PendingPowerApproval:
        with self._lock:
            item = self._power_approvals.get(approval_id)
        if item is None:
            raise KeyError(approval_id)
        if item.status != "pending":
            raise WindowsControlError(f"Approval is already '{item.status}'.")
        self._require_permission(
            "system.power",
            actor_id=actor_id,
            action=f"system.power.{item.action}",
            resource=f"windows.power.{item.action}",
            audit_log=audit_log,
        )
        result = self._executor.power_action(item.action)
        item.status = "approved"
        item.decided_at = datetime.now(UTC)
        item.result = result
        self._audit(
            audit_log,
            event_type=AuditEventType.APPROVAL_DECISION,
            actor_id=actor_id,
            action=f"system.power.approve.{item.action}",
            outcome=AuditOutcome.ALLOWED,
            resource=f"windows.power.{item.action}",
            reason=f"User approved power action '{item.action}'.",
        )
        return item

    def reject_power_action(
        self,
        approval_id: str,
        *,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> PendingPowerApproval:
        with self._lock:
            item = self._power_approvals.get(approval_id)
        if item is None:
            raise KeyError(approval_id)
        if item.status != "pending":
            raise WindowsControlError(f"Approval is already '{item.status}'.")
        item.status = "rejected"
        item.decided_at = datetime.now(UTC)
        self._audit(
            audit_log,
            event_type=AuditEventType.APPROVAL_DECISION,
            actor_id=actor_id,
            action=f"system.power.reject.{item.action}",
            outcome=AuditOutcome.DENIED,
            resource=f"windows.power.{item.action}",
            reason=f"User rejected power action '{item.action}'.",
        )
        return item


class WindowsControlPlugin:
    """Official plugin manifest & ExtensionAPI registration for windows-control."""

    def __init__(
        self,
        *,
        service: WindowsControlService | None = None,
        version: str = "1.0.0",
    ) -> None:
        self._service = service or WindowsControlService()
        self._manifest = create_manifest(
            plugin_id="agent.windows-control",
            name="Windows System Control",
            version=version,
            entrypoint="agent.windows_control:WindowsControlPlugin",
            extension_types=("tool",),
            description="Safe Windows volume, power approval, and allowlisted app launcher.",
            author="Agent Core Team",
            min_core_version="0.1.0",
            requested_permissions=SYSTEM_PERMISSIONS,
            trusted=True,
        )

    @property
    def manifest(self) -> PluginManifest:
        return self._manifest

    @property
    def service(self) -> WindowsControlService:
        return self._service

    def register(self, api: ExtensionAPI) -> None:
        api.register(
            plugin_id=self._manifest.plugin_id,
            extension_type="tool",
            name="windows_volume",
            target=lambda payload: self._service.volume(
                action=payload["action"],
                value=payload.get("value"),
            ),
            metadata={"permission": "system.volume"},
        )
        api.register(
            plugin_id=self._manifest.plugin_id,
            extension_type="tool",
            name="windows_power",
            target=lambda payload: self._service.propose_power_action(payload["action"]),
            metadata={"permission": "system.power", "requires_approval": True},
        )
        api.register(
            plugin_id=self._manifest.plugin_id,
            extension_type="tool",
            name="windows_app_launch",
            target=lambda payload: self._service.launch_app(payload["app_id"]),
            metadata={"permission": "system.apps"},
        )
