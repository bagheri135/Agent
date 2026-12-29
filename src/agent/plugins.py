"""Plugin manifest, Extension API, Manager, Host, Permission Broker, and Sandbox (Phase 11)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from agent.secrets import redact

ExtensionType = Literal[
    "ai_provider",
    "tool",
    "connector",
    "trigger",
    "ui_extension",
]
PluginState = Literal["installed", "enabled", "disabled", "failed", "uninstalled"]

VALID_EXTENSION_TYPES: tuple[ExtensionType, ...] = (
    "ai_provider",
    "tool",
    "connector",
    "trigger",
    "ui_extension",
)

_PLUGIN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:[-+][A-Za-z0-9.-]+)?$")


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class PluginError(RuntimeError):
    """Base exception for plugin lifecycle, permissions, and execution."""


class PluginManifestError(PluginError):
    """Raised when a plugin manifest is missing required fields or invalid."""


class PluginCompatibilityError(PluginError):
    """Raised when a plugin version is incompatible with the Core version."""


class PluginPermissionError(PluginError):
    """Raised when a plugin lacks explicit user consent for a required permission."""


class PluginExecutionError(PluginError):
    """Raised when a plugin handler or isolated subprocess fails."""


class PluginTimeoutError(PluginExecutionError):
    """Raised when an isolated plugin exceeds its execution timeout."""


# ---------------------------------------------------------------------------
# p11-manifest: SemVer compatibility & PluginManifest
# ---------------------------------------------------------------------------


def parse_semver(version: str) -> tuple[int, int, int]:
    """Parse a semantic version string (e.g. '1.2.3') into a comparable tuple."""
    match = _SEMVER_RE.match(version.strip())
    if match is None:
        raise PluginManifestError(f"Invalid semantic version: '{version}'.")
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def is_version_compatible(
    core_version: str,
    *,
    min_core_version: str = "0.0.0",
    max_core_version: str | None = None,
) -> bool:
    """Return True if core_version satisfies [min_core_version, max_core_version]."""
    core = parse_semver(core_version)
    minimum = parse_semver(min_core_version)
    if core < minimum:
        return False
    if max_core_version is not None:
        maximum = parse_semver(max_core_version)
        if core > maximum:
            return False
    return True


@dataclass(frozen=True, slots=True)
class PluginManifest:
    """Declarative metadata, version compatibility, and permission request for a plugin."""

    plugin_id: str
    name: str
    version: str
    entrypoint: str
    extension_types: tuple[ExtensionType, ...]
    description: str = ""
    author: str = ""
    min_core_version: str = "0.1.0"
    max_core_version: str | None = None
    requested_permissions: frozenset[str] = field(default_factory=frozenset)
    trusted: bool = False

    def __post_init__(self) -> None:
        if not _PLUGIN_ID_RE.match(self.plugin_id):
            raise PluginManifestError(f"Invalid plugin_id: '{self.plugin_id}'.")
        if not self.name.strip():
            raise PluginManifestError("Plugin name must not be empty.")
        parse_semver(self.version)
        parse_semver(self.min_core_version)
        if self.max_core_version is not None:
            parse_semver(self.max_core_version)
            if parse_semver(self.max_core_version) < parse_semver(self.min_core_version):
                raise PluginManifestError("max_core_version must be >= min_core_version.")
        if not self.entrypoint.strip():
            raise PluginManifestError("Plugin entrypoint must not be empty.")
        if not self.extension_types:
            raise PluginManifestError("At least one extension_type is required.")
        for ext_type in self.extension_types:
            if ext_type not in VALID_EXTENSION_TYPES:
                raise PluginManifestError(f"Unsupported extension_type: '{ext_type}'.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "plugin_id": self.plugin_id,
            "name": self.name,
            "version": self.version,
            "entrypoint": self.entrypoint,
            "extension_types": list(self.extension_types),
            "description": self.description,
            "author": self.author,
            "min_core_version": self.min_core_version,
            "max_core_version": self.max_core_version,
            "requested_permissions": sorted(self.requested_permissions),
            "trusted": self.trusted,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PluginManifest:
        if not isinstance(data, Mapping):
            raise PluginManifestError("Manifest data must be a mapping.")
        try:
            ext_raw = data["extension_types"]
            if not isinstance(ext_raw, Sequence) or isinstance(ext_raw, (str, bytes)):
                raise PluginManifestError("extension_types must be a list of strings.")
            perms_raw = data.get("requested_permissions", ())
            if not isinstance(perms_raw, Sequence) or isinstance(perms_raw, (str, bytes)):
                raise PluginManifestError("requested_permissions must be a list of strings.")
            return cls(
                plugin_id=str(data["plugin_id"]),
                name=str(data["name"]),
                version=str(data["version"]),
                entrypoint=str(data["entrypoint"]),
                extension_types=tuple(str(x) for x in ext_raw),  # type: ignore[arg-type]
                description=str(data.get("description", "")),
                author=str(data.get("author", "")),
                min_core_version=str(data.get("min_core_version", "0.1.0")),
                max_core_version=(
                    str(data["max_core_version"])
                    if data.get("max_core_version") is not None
                    else None
                ),
                requested_permissions=frozenset(str(p) for p in perms_raw),
                trusted=bool(data.get("trusted", False)),
            )
        except KeyError as exc:
            raise PluginManifestError(f"Missing required manifest field: {exc}") from exc


# ---------------------------------------------------------------------------
# p11-extension-api & p11-types: Official Extension API
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RegisteredExtension:
    """One active extension registered by a plugin against an ExtensionType."""

    plugin_id: str
    extension_type: ExtensionType
    name: str
    target: Any
    metadata: dict[str, Any] = field(default_factory=dict)


class ExtensionAPI:
    """Central registry exposing official extension points for all 5 extension types."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._extensions: dict[tuple[ExtensionType, str], RegisteredExtension] = {}

    def register(
        self,
        *,
        plugin_id: str,
        extension_type: ExtensionType,
        name: str,
        target: Any,
        metadata: Mapping[str, Any] | None = None,
    ) -> RegisteredExtension:
        if extension_type not in VALID_EXTENSION_TYPES:
            raise PluginManifestError(f"Unsupported extension_type: '{extension_type}'.")
        if not name.strip():
            raise PluginError("Extension name must not be empty.")
        entry = RegisteredExtension(
            plugin_id=plugin_id,
            extension_type=extension_type,
            name=name,
            target=target,
            metadata=dict(metadata) if metadata else {},
        )
        with self._lock:
            self._extensions[(extension_type, name)] = entry
        return entry

    def get(self, extension_type: ExtensionType, name: str) -> RegisteredExtension:
        with self._lock:
            entry = self._extensions.get((extension_type, name))
        if entry is None:
            raise KeyError(f"Extension '{extension_type}:{name}' is not registered.")
        return entry

    def list_extensions(
        self,
        *,
        extension_type: ExtensionType | None = None,
        plugin_id: str | None = None,
    ) -> list[RegisteredExtension]:
        with self._lock:
            items = list(self._extensions.values())
        if extension_type is not None:
            items = [e for e in items if e.extension_type == extension_type]
        if plugin_id is not None:
            items = [e for e in items if e.plugin_id == plugin_id]
        items.sort(key=lambda e: (e.extension_type, e.name))
        return items

    def unregister_plugin(self, plugin_id: str) -> int:
        with self._lock:
            keys = [k for k, v in self._extensions.items() if v.plugin_id == plugin_id]
            for key in keys:
                del self._extensions[key]
        return len(keys)


# ---------------------------------------------------------------------------
# p11-permissions: Permission Broker with explicit consent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PermissionConsent:
    """Explicit grant or denial decision for one plugin permission."""

    plugin_id: str
    permission: str
    granted: bool
    decided_by: str
    decided_at: datetime = field(default_factory=_utc_now)


class PermissionBroker:
    """Enforces explicit user consent before plugins access protected capabilities."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._consents: dict[tuple[str, str], PermissionConsent] = {}

    def grant(
        self,
        plugin_id: str,
        permissions: Sequence[str] | frozenset[str],
        *,
        granted_by: str,
    ) -> None:
        if not granted_by.strip():
            raise ValueError("granted_by must not be empty.")
        with self._lock:
            for perm in permissions:
                clean = perm.strip()
                if not clean:
                    continue
                self._consents[(plugin_id, clean)] = PermissionConsent(
                    plugin_id=plugin_id,
                    permission=clean,
                    granted=True,
                    decided_by=granted_by,
                )

    def revoke(
        self,
        plugin_id: str,
        permissions: Sequence[str] | frozenset[str] | None = None,
        *,
        revoked_by: str = "system",
    ) -> None:
        with self._lock:
            if permissions is None:
                keys = [k for k in self._consents if k[0] == plugin_id]
                for key in keys:
                    self._consents[key] = PermissionConsent(
                        plugin_id=key[0],
                        permission=key[1],
                        granted=False,
                        decided_by=revoked_by,
                    )
            else:
                for perm in permissions:
                    self._consents[(plugin_id, perm)] = PermissionConsent(
                        plugin_id=plugin_id,
                        permission=perm,
                        granted=False,
                        decided_by=revoked_by,
                    )

    def has_permission(self, plugin_id: str, permission: str) -> bool:
        with self._lock:
            consent = self._consents.get((plugin_id, permission))
        return consent is not None and consent.granted

    def missing_permissions(
        self,
        plugin_id: str,
        required: Sequence[str] | frozenset[str],
    ) -> list[str]:
        return sorted(p for p in required if not self.has_permission(plugin_id, p))

    def require_permissions(
        self,
        plugin_id: str,
        required: Sequence[str] | frozenset[str],
    ) -> None:
        missing = self.missing_permissions(plugin_id, required)
        if missing:
            raise PluginPermissionError(
                f"Plugin '{plugin_id}' lacks explicit consent for permissions: "
                f"{', '.join(missing)}."
            )


# ---------------------------------------------------------------------------
# p11-manager: Plugin lifecycle (install, enable, disable, upgrade, uninstall)
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class InstalledPlugin:
    """Lifecycle record for one installed plugin."""

    manifest: PluginManifest
    state: PluginState = "installed"
    installed_at: datetime = field(default_factory=_utc_now)
    updated_at: datetime = field(default_factory=_utc_now)
    last_error: str | None = None


class PluginManager:
    """Manages plugin installation, compatibility checks, upgrades, and removal."""

    def __init__(
        self,
        *,
        core_version: str = "0.1.0",
        extension_api: ExtensionAPI | None = None,
        permission_broker: PermissionBroker | None = None,
    ) -> None:
        parse_semver(core_version)
        self._lock = threading.Lock()
        self._core_version = core_version
        self._api = extension_api if extension_api is not None else ExtensionAPI()
        self._permissions = (
            permission_broker if permission_broker is not None else PermissionBroker()
        )
        self._plugins: dict[str, InstalledPlugin] = {}

    @property
    def extension_api(self) -> ExtensionAPI:
        return self._api

    @property
    def permission_broker(self) -> PermissionBroker:
        return self._permissions

    def _assert_compatible(self, manifest: PluginManifest) -> None:
        if not is_version_compatible(
            self._core_version,
            min_core_version=manifest.min_core_version,
            max_core_version=manifest.max_core_version,
        ):
            raise PluginCompatibilityError(
                f"Plugin '{manifest.plugin_id}' v{manifest.version} is incompatible "
                f"with Core v{self._core_version}."
            )

    def install(self, manifest: PluginManifest) -> InstalledPlugin:
        self._assert_compatible(manifest)
        now = _utc_now()
        with self._lock:
            if manifest.plugin_id in self._plugins:
                raise PluginError(
                    f"Plugin '{manifest.plugin_id}' is already installed. Use upgrade()."
                )
            record = InstalledPlugin(
                manifest=manifest,
                state="installed",
                installed_at=now,
                updated_at=now,
            )
            self._plugins[manifest.plugin_id] = record
            return record

    def upgrade(self, new_manifest: PluginManifest) -> InstalledPlugin:
        self._assert_compatible(new_manifest)
        with self._lock:
            record = self._plugins.get(new_manifest.plugin_id)
            if record is None:
                raise KeyError(f"Plugin '{new_manifest.plugin_id}' is not installed.")
            old_ver = parse_semver(record.manifest.version)
            new_ver = parse_semver(new_manifest.version)
            if new_ver <= old_ver:
                raise PluginCompatibilityError(
                    f"Upgrade version {new_manifest.version} must be greater than "
                    f"current version {record.manifest.version}."
                )
            old_perms = record.manifest.requested_permissions
            new_perms = new_manifest.requested_permissions
            record.manifest = new_manifest
            record.updated_at = _utc_now()
            record.last_error = None
            # If upgraded plugin asks for newly added permissions, require re-consent.
            if new_perms - old_perms:
                missing = self._permissions.missing_permissions(
                    new_manifest.plugin_id, new_perms
                )
                if missing and record.state == "enabled":
                    record.state = "disabled"
                    self._api.unregister_plugin(new_manifest.plugin_id)
            return record

    def enable(self, plugin_id: str) -> InstalledPlugin:
        with self._lock:
            record = self._plugins.get(plugin_id)
            if record is None:
                raise KeyError(f"Plugin '{plugin_id}' is not installed.")
        self._permissions.require_permissions(plugin_id, record.manifest.requested_permissions)
        with self._lock:
            record.state = "enabled"
            record.updated_at = _utc_now()
            record.last_error = None
            return record

    def disable(self, plugin_id: str) -> InstalledPlugin:
        with self._lock:
            record = self._plugins.get(plugin_id)
            if record is None:
                raise KeyError(f"Plugin '{plugin_id}' is not installed.")
            record.state = "disabled"
            record.updated_at = _utc_now()
        self._api.unregister_plugin(plugin_id)
        return record

    def uninstall(self, plugin_id: str) -> bool:
        with self._lock:
            removed = self._plugins.pop(plugin_id, None) is not None
        if removed:
            self._api.unregister_plugin(plugin_id)
            self._permissions.revoke(plugin_id, revoked_by="uninstall")
        return removed

    def get(self, plugin_id: str) -> InstalledPlugin:
        with self._lock:
            record = self._plugins.get(plugin_id)
        if record is None:
            raise KeyError(f"Plugin '{plugin_id}' is not installed.")
        return record

    def list_plugins(self, *, state: PluginState | None = None) -> list[InstalledPlugin]:
        with self._lock:
            items = list(self._plugins.values())
        if state is not None:
            items = [p for p in items if p.state == state]
        items.sort(key=lambda p: p.manifest.plugin_id)
        return items


# ---------------------------------------------------------------------------
# p11-host: Plugin Host mediating Core <-> Plugin calls
# ---------------------------------------------------------------------------


PluginHandler = Callable[[str, Mapping[str, Any]], Any]


class PluginHost:
    """Hosts plugin handlers and mediates permission-checked calls from Core."""

    def __init__(self, manager: PluginManager) -> None:
        self._lock = threading.Lock()
        self._manager = manager
        self._handlers: dict[str, PluginHandler] = {}

    def register_handler(self, plugin_id: str, handler: PluginHandler) -> None:
        self._manager.get(plugin_id)
        with self._lock:
            self._handlers[plugin_id] = handler

    def invoke(
        self,
        plugin_id: str,
        action: str,
        payload: Mapping[str, Any] | None = None,
        *,
        required_permissions: Sequence[str] = (),
    ) -> Any:
        record = self._manager.get(plugin_id)
        if record.state != "enabled":
            raise PluginError(f"Plugin '{plugin_id}' is not enabled (state={record.state}).")
        all_perms = set(record.manifest.requested_permissions) | set(required_permissions)
        self._manager.permission_broker.require_permissions(plugin_id, list(all_perms))

        with self._lock:
            handler = self._handlers.get(plugin_id)
        if handler is None:
            raise PluginExecutionError(f"No handler registered for plugin '{plugin_id}'.")

        try:
            return handler(action, dict(payload) if payload else {})
        except Exception as exc:
            err_msg = str(redact(str(exc)))
            record.last_error = err_msg
            record.state = "failed"
            raise PluginExecutionError(
                f"Plugin '{plugin_id}' failed during '{action}': {err_msg}"
            ) from exc


# ---------------------------------------------------------------------------
# p11-isolation: Subprocess sandbox for untrusted plugins
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class IsolatedExecutionResult:
    """Result returned by IsolatedPluginRunner."""

    ok: bool
    output: Any = None
    error: str | None = None
    duration_ms: float = 0.0


class IsolatedPluginRunner:
    """Runs untrusted Python plugin code in a separate isolated subprocess."""

    def __init__(self, *, default_timeout_seconds: float = 5.0) -> None:
        if default_timeout_seconds <= 0:
            raise ValueError("default_timeout_seconds must be > 0")
        self._default_timeout = default_timeout_seconds

    def run_code(
        self,
        code: str,
        payload: Mapping[str, Any] | None = None,
        *,
        timeout_seconds: float | None = None,
    ) -> IsolatedExecutionResult:
        """Execute plugin snippet defining `run(payload) -> json-serializable` in isolation."""
        timeout = timeout_seconds if timeout_seconds is not None else self._default_timeout
        bootstrap = (
            "import json, sys\n"
            "_payload = json.loads(sys.stdin.read() or '{}')\n"
            "_ns = {}\n"
            f"exec({code!r}, _ns)\n"
            "_fn = _ns.get('run')\n"
            "if not callable(_fn):\n"
            "    raise RuntimeError('Plugin must define a callable run(payload)')\n"
            "_res = _fn(_payload)\n"
            "sys.stdout.write(json.dumps({'ok': True, 'output': _res}))\n"
        )
        stdin_data = json.dumps(dict(payload) if payload else {})
        start = time.perf_counter()
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-c", bootstrap],
                input=stdin_data,
                capture_output=True,
                text=True,
                timeout=timeout,
                env={"PYTHONNOUSERSITE": "1"},
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise PluginTimeoutError(
                f"Isolated plugin timed out after {timeout}s."
            ) from exc

        duration_ms = round((time.perf_counter() - start) * 1000.0, 3)
        if proc.returncode != 0:
            err = str(redact((proc.stderr or "plugin exited non-zero").strip()))[:500]
            return IsolatedExecutionResult(ok=False, error=err, duration_ms=duration_ms)

        try:
            parsed = json.loads(proc.stdout)
        except Exception as exc:
            return IsolatedExecutionResult(
                ok=False,
                error=f"Invalid JSON from isolated plugin: {exc}",
                duration_ms=duration_ms,
            )
        return IsolatedExecutionResult(
            ok=True,
            output=parsed.get("output"),
            duration_ms=duration_ms,
        )
