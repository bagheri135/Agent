"""End-to-end v1.0 acceptance tests covering marketplace signing and integrated subsystems."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent.audit import AuditLog
from agent.collaboration import (
    AgentMessageBus,
    DelegationManager,
    DelegationRequest,
    ExecutionCoordinator,
    MissionPlanner,
    Subtask,
)
from agent.main import create_app
from agent.marketplace import (
    MarketplaceSecurityError,
    PluginMarketplace,
    sign_plugin_package,
)
from agent.plugin_sdk import SampleEchoToolPlugin
from agent.plugins import PluginHost, PluginManager
from agent.providers import (
    AgentModelRouter,
    ChatMessage,
    MockProvider,
    ModelConfig,
    ModelGateway,
    ProviderRegistry,
)


def test_marketplace_signing_publisher_trust_and_search() -> None:
    sample = SampleEchoToolPlugin(version="1.0.0")
    package = b"fake-plugin-wheel-bytes-v1"
    signing_key = "dev-signing-key-placeholder"
    sig = sign_plugin_package(package, signing_key)

    market = PluginMarketplace(trusted_publishers=("agent-core",))

    with pytest.raises(MarketplaceSecurityError):
        market.publish(
            manifest=sample.manifest,
            publisher="agent-core",
            package_bytes=package,
            signature_hex="deadbeef",
            signing_key=signing_key,
        )

    with pytest.raises(MarketplaceSecurityError):
        market.publish(
            manifest=sample.manifest,
            publisher="unknown-author",
            package_bytes=package,
            signature_hex=sig,
            signing_key=signing_key,
            require_verified_publisher=True,
        )

    entry = market.publish(
        manifest=sample.manifest,
        publisher="agent-core",
        package_bytes=package,
        signature_hex=sig,
        signing_key=signing_key,
        summary="Official echo tool example.",
        tags=("echo", "sdk"),
        require_verified_publisher=True,
    )
    assert entry.verified_publisher is True
    assert market.list_versions(sample.manifest.plugin_id) == ["1.0.0"]
    assert len(market.search(query="echo", extension_type="tool", verified_only=True)) == 1
    assert market.search(query="nonexistent") == []


def test_v1_end_to_end_acceptance() -> None:
    # 1. FastAPI + Health + Dashboard UI
    app = create_app()
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        dash = client.get("/dashboard")
        assert dash.status_code == 200
        assert "Agent Control" in dash.text

    # 2. Model Provider Gateway
    mock_provider = MockProvider(provider_name="local", response_text="v1 ready")
    gateway = ModelGateway(
        registry=ProviderRegistry([mock_provider]),
        router=AgentModelRouter(default_config=ModelConfig(provider="local", model="demo")),
    )
    model_resp = gateway.generate_for_agent(
        "lead",
        [ChatMessage(role="user", content="status check")],
    )
    assert model_resp.text == "v1 ready"

    # 3. Multi-agent Delegation + Planning + Audit verification
    audit_log = AuditLog()
    bus = AgentMessageBus()
    delegation = DelegationManager(bus=bus)
    del_res = delegation.delegate(
        DelegationRequest(
            from_agent_id="lead",
            to_agent_id="worker",
            task_payload={"step": "verify"},
        ),
        lambda r: f"ok:{r.task_payload['step']}",
    )
    assert del_res.ok is True
    assert del_res.result == "ok:verify"

    plan = MissionPlanner().create_plan(
        root_agent_id="lead",
        objective="Release v1",
        subtasks=[
            Subtask("build", "Build"),
            Subtask("ship", "Ship", depends_on=("build",)),
        ],
    )
    done = ExecutionCoordinator().run_plan(plan, lambda s, _: f"{s.subtask_id}:done")
    assert done.status == "succeeded"
    assert audit_log.verify().valid is True

    # 4. Plugin lifecycle + SDK reference plugin
    plugin_mgr = PluginManager(core_version="1.0.0")
    sample = SampleEchoToolPlugin()
    plugin_mgr.install(sample.manifest)
    plugin_mgr.permission_broker.grant(
        sample.manifest.plugin_id,
        sample.manifest.requested_permissions,
        granted_by="release-check",
    )
    plugin_mgr.enable(sample.manifest.plugin_id)
    host = PluginHost(plugin_mgr)
    host.register_handler(sample.manifest.plugin_id, sample.handle)
    assert host.invoke(sample.manifest.plugin_id, "ping", {"v": "1.0"}) == {
        "action": "ping",
        "echo": {"v": "1.0"},
    }
