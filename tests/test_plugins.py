"""Tests for Phase 11 plugins, manifests, permissions, host, isolation, and SDK."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.plugin_sdk import (
    SampleEchoToolPlugin,
    create_manifest,
    validate_plugin_manifest_file,
)
from agent.plugins import (
    VALID_EXTENSION_TYPES,
    ExtensionAPI,
    IsolatedPluginRunner,
    PluginCompatibilityError,
    PluginExecutionError,
    PluginHost,
    PluginManager,
    PluginManifest,
    PluginManifestError,
    PluginPermissionError,
    PluginTimeoutError,
    is_version_compatible,
)

SECRET = "sk-plugin-secret-222222"


def test_manifest_validation_and_version_compatibility() -> None:
    assert is_version_compatible("1.2.0", min_core_version="1.0.0", max_core_version="1.9.9")
    assert not is_version_compatible("0.9.0", min_core_version="1.0.0")
    assert not is_version_compatible("2.0.0", min_core_version="1.0.0", max_core_version="1.9.9")

    with pytest.raises(PluginManifestError):
        create_manifest(
            plugin_id="BAD ID",
            name="Bad",
            version="1.0.0",
            entrypoint="mod:cls",
            extension_types=("tool",),
        )
    with pytest.raises(PluginManifestError):
        create_manifest(
            plugin_id="valid-id",
            name="Bad Version",
            version="not-semver",
            entrypoint="mod:cls",
            extension_types=("tool",),
        )
    with pytest.raises(PluginManifestError):
        PluginManifest.from_dict({"plugin_id": "missing-fields"})


def test_extension_api_supports_all_five_extension_types() -> None:
    api = ExtensionAPI()
    for ext_type in VALID_EXTENSION_TYPES:
        api.register(
            plugin_id="agent.multi",
            extension_type=ext_type,
            name=f"demo-{ext_type}",
            target=lambda x: x,
        )
    assert len(api.list_extensions()) == 5
    for ext_type in VALID_EXTENSION_TYPES:
        assert len(api.list_extensions(extension_type=ext_type)) == 1
    assert api.unregister_plugin("agent.multi") == 5
    assert api.list_extensions() == []


def test_plugin_lifecycle_permissions_upgrade_and_host_failure() -> None:
    manager = PluginManager(core_version="1.2.0")
    host = PluginHost(manager)

    incompatible = create_manifest(
        plugin_id="agent.future",
        name="Future Plugin",
        version="1.0.0",
        entrypoint="pkg:Future",
        extension_types=("connector",),
        min_core_version="2.0.0",
    )
    with pytest.raises(PluginCompatibilityError):
        manager.install(incompatible)

    sample = SampleEchoToolPlugin(version="1.0.0")
    manager.install(sample.manifest)
    host.register_handler(sample.manifest.plugin_id, sample.handle)

    # Cannot enable without explicit permission consent
    with pytest.raises(PluginPermissionError):
        manager.enable(sample.manifest.plugin_id)

    manager.permission_broker.grant(
        sample.manifest.plugin_id,
        sample.manifest.requested_permissions,
        granted_by="owner",
    )
    manager.enable(sample.manifest.plugin_id)
    sample.register(manager.extension_api)

    out = host.invoke(sample.manifest.plugin_id, "ping", {"msg": "hello"})
    assert out == {"action": "ping", "echo": {"msg": "hello"}}

    # Upgrade to same/older version is rejected
    with pytest.raises(PluginCompatibilityError):
        manager.upgrade(sample.manifest)

    # Upgrade adding a new permission disables plugin until re-consented
    upgraded_manifest = create_manifest(
        plugin_id=sample.manifest.plugin_id,
        name=sample.manifest.name,
        version="1.1.0",
        entrypoint=sample.manifest.entrypoint,
        extension_types=sample.manifest.extension_types,
        min_core_version="0.1.0",
        requested_permissions=("tool.echo", "network.outbound"),
    )
    manager.upgrade(upgraded_manifest)
    assert manager.get(sample.manifest.plugin_id).state == "disabled"
    assert manager.extension_api.list_extensions(plugin_id=sample.manifest.plugin_id) == []

    # Re-grant, re-enable, and verify secret redaction on plugin crash
    manager.permission_broker.grant(
        sample.manifest.plugin_id, ("network.outbound",), granted_by="owner"
    )
    manager.enable(sample.manifest.plugin_id)

    def _boom(_: str, __: object) -> None:
        raise RuntimeError(f"exploded api_key={SECRET}")

    host.register_handler(sample.manifest.plugin_id, _boom)
    with pytest.raises(PluginExecutionError) as exc_info:
        host.invoke(sample.manifest.plugin_id, "explode")
    assert SECRET not in str(exc_info.value)
    assert manager.get(sample.manifest.plugin_id).state == "failed"

    assert manager.uninstall(sample.manifest.plugin_id) is True
    assert manager.list_plugins() == []


def test_isolated_plugin_runner_sandbox_and_timeout() -> None:
    runner = IsolatedPluginRunner(default_timeout_seconds=3.0)

    ok = runner.run_code(
        "def run(payload):\n    return {'sum': payload['a'] + payload['b']}\n",
        {"a": 4, "b": 9},
    )
    assert ok.ok is True
    assert ok.output == {"sum": 13}

    crash = runner.run_code(
        f"def run(payload):\n    raise ValueError('bad token={SECRET}')\n",
    )
    assert crash.ok is False
    assert crash.error is not None and SECRET not in crash.error

    with pytest.raises(PluginTimeoutError):
        runner.run_code(
            "import time\ndef run(payload):\n    time.sleep(2.0)\n    return 1\n",
            timeout_seconds=0.2,
        )


def test_sdk_manifest_file_validator(tmp_path: Path) -> None:
    sample = SampleEchoToolPlugin()
    manifest_file = tmp_path / "plugin.json"
    manifest_file.write_text(json.dumps(sample.manifest.to_dict()), encoding="utf-8")

    loaded = validate_plugin_manifest_file(manifest_file)
    assert loaded.plugin_id == sample.manifest.plugin_id
    assert loaded.version == sample.manifest.version

    with pytest.raises(PluginManifestError):
        validate_plugin_manifest_file(tmp_path / "missing.json")
