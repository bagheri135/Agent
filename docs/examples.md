# Starter Examples & Agent Templates

## 1. Local Ollama Assistant with Fallback
```python
from agent.providers import (
    AgentModelRouter, ChatMessage, MockProvider, ModelConfig, ModelGateway,
    OllamaProvider, ProviderRegistry,
)

registry = ProviderRegistry([
    OllamaProvider(),
    MockProvider(provider_name="backup", response_text="fallback response"),
])
router = AgentModelRouter(
    default_config=ModelConfig(provider="ollama", model="llama3.2"),
    default_fallbacks=(ModelConfig(provider="backup", model="local-fallback"),),
)
gateway = ModelGateway(registry=registry, router=router)
reply = gateway.generate_for_agent("assistant", [ChatMessage(role="user", content="Hello!")])
print(reply.text)
```

## 2. Multi-Agent Mission Pipeline
```python
from agent.collaboration import ExecutionCoordinator, MissionPlanner, Subtask

plan = MissionPlanner().create_plan(
    root_agent_id="lead",
    objective="Research and draft summary",
    subtasks=[
        Subtask("research", "Gather facts", assigned_agent_id="researcher"),
        Subtask("draft", "Write summary", assigned_agent_id="writer", depends_on=("research",)),
    ],
)
result = ExecutionCoordinator().run_plan(
    plan,
    lambda task, upstream: {"done": task.subtask_id, "deps": list(upstream)},
)
print(result.status)
```

## 3. Official SDK Tool Plugin
```python
from agent.plugin_sdk import SampleEchoToolPlugin
from agent.plugins import PluginHost, PluginManager

manager = PluginManager(core_version="1.0.0")
plugin = SampleEchoToolPlugin()
manager.install(plugin.manifest)
manager.permission_broker.grant(
    plugin.manifest.plugin_id, plugin.manifest.requested_permissions, granted_by="owner"
)
manager.enable(plugin.manifest.plugin_id)
plugin.register(manager.extension_api)

host = PluginHost(manager)
host.register_handler(plugin.manifest.plugin_id, plugin.handle)
print(host.invoke(plugin.manifest.plugin_id, "echo", {"hello": "world"}))
```
