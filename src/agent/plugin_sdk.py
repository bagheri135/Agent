"""Plugin SDK helpers, manifest validator, and official sample plugin (p11-sdk)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from agent.plugins import ExtensionAPI, ExtensionType, PluginManifest, PluginManifestError


class BasePlugin(Protocol):
    """Minimal SDK interface implemented by official and third-party plugins."""

    @property
    def manifest(self) -> PluginManifest: ...

    def register(self, api: ExtensionAPI) -> None: ...


def create_manifest(
    *,
    plugin_id: str,
    name: str,
    version: str,
    entrypoint: str,
    extension_types: Sequence[ExtensionType],
    description: str = "",
    author: str = "",
    min_core_version: str = "0.1.0",
    max_core_version: str | None = None,
    requested_permissions: Sequence[str] = (),
    trusted: bool = False,
) -> PluginManifest:
    """Convenience builder returning a validated PluginManifest."""
    return PluginManifest(
        plugin_id=plugin_id,
        name=name,
        version=version,
        entrypoint=entrypoint,
        extension_types=tuple(extension_types),
        description=description,
        author=author,
        min_core_version=min_core_version,
        max_core_version=max_core_version,
        requested_permissions=frozenset(requested_permissions),
        trusted=trusted,
    )


def validate_plugin_manifest_file(path: str | Path) -> PluginManifest:
    """Load and validate a JSON plugin manifest file from disk."""
    manifest_path = Path(path)
    if not manifest_path.exists():
        raise PluginManifestError(f"Manifest file not found: {manifest_path}")
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise PluginManifestError(f"Failed to parse manifest JSON: {exc}") from exc
    return PluginManifest.from_dict(data)


class SampleEchoToolPlugin:
    """Official reference plugin registering a 'tool' and a 'trigger' extension."""

    def __init__(self, *, version: str = "1.0.0") -> None:
        self._manifest = create_manifest(
            plugin_id="agent.sample-echo",
            name="Sample Echo Tool",
            version=version,
            entrypoint="agent.plugin_sdk:SampleEchoToolPlugin",
            extension_types=("tool", "trigger"),
            description="Official SDK example plugin that echoes input payloads.",
            author="Agent Core Team",
            min_core_version="0.1.0",
            requested_permissions=("tool.echo",),
            trusted=True,
        )

    @property
    def manifest(self) -> PluginManifest:
        return self._manifest

    def handle(self, action: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        return {"action": action, "echo": dict(payload)}

    def register(self, api: ExtensionAPI) -> None:
        api.register(
            plugin_id=self._manifest.plugin_id,
            extension_type="tool",
            name="echo",
            target=self.handle,
            metadata={"sdk": "v1"},
        )
        api.register(
            plugin_id=self._manifest.plugin_id,
            extension_type="trigger",
            name="on_echo",
            target=lambda event: {"triggered": True, "event": event},
        )
