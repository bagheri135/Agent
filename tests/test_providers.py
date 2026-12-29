"""Tests for Phase 9 model providers, Ollama, routing, context, fallback, and budget."""

from __future__ import annotations

import json
import urllib.error

import pytest

from agent.observability import ModelUsageTracker
from agent.providers import (
    AgentModelRouter,
    BudgetLimit,
    BudgetTracker,
    ChatMessage,
    ContextWindowManager,
    MockProvider,
    ModelBudgetExceededError,
    ModelConfig,
    ModelContextLimitError,
    ModelGateway,
    ModelPricing,
    ModelProvider,
    ModelProviderError,
    ModelRateLimitError,
    ModelRequest,
    ModelTimeoutError,
    ModelUnavailableError,
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderRegistry,
)

SECRET_TOKEN = "sk-provider-secret-987654"


def test_provider_interface_and_registry() -> None:
    mock = MockProvider(provider_name="local-mock", response_text="hello")
    assert isinstance(mock, ModelProvider)
    assert mock.capabilities().is_local is True
    assert mock.health_check() is True

    registry = ProviderRegistry([mock])
    assert registry.list_names() == ["local-mock"]
    assert registry.get("LOCAL-MOCK") is mock
    with pytest.raises(KeyError):
        registry.get("missing")


def test_ollama_provider_chat_and_error_mapping() -> None:
    captured: dict[str, object] = {}

    def _ok_transport(
        method: str,
        url: str,
        body: bytes | None,
        headers: dict[str, str],
        timeout: float,
    ) -> tuple[int, bytes]:
        captured["method"] = method
        captured["url"] = url
        captured["headers"] = headers
        captured["timeout"] = timeout
        captured["payload"] = json.loads(body.decode("utf-8")) if body else None
        if url.endswith("/api/tags"):
            return 200, b'{"models":[]}'
        return (
            200,
            json.dumps(
                {
                    "model": "llama3.2",
                    "done": True,
                    "done_reason": "stop",
                    "message": {"role": "assistant", "content": "local reply"},
                    "prompt_eval_count": 12,
                    "eval_count": 5,
                }
            ).encode("utf-8"),
        )

    provider = OllamaProvider(transport=_ok_transport)
    assert provider.health_check() is True
    assert provider.capabilities().is_local is True

    req = ModelRequest(
        messages=(
            ChatMessage(role="system", content="You are concise."),
            ChatMessage(role="user", content="Ping"),
        ),
        config=ModelConfig(provider="ollama", model="llama3.2", timeout_seconds=12.0),
        correlation_id="corr-123",
    )
    resp = provider.generate(req)
    assert resp.text == "local reply"
    assert resp.provider == "ollama"
    assert resp.usage.prompt_tokens == 12
    assert resp.usage.completion_tokens == 5
    assert resp.usage.total_tokens == 17
    assert str(captured["url"]).endswith("/api/chat")
    assert captured["timeout"] == 12.0
    assert captured["headers"]["X-Correlation-ID"] == "corr-123"  # type: ignore[index]

    with pytest.raises(ValueError):
        OllamaProvider(scheme="ftp", host="invalid", port=21)

    def _timeout_transport(*_: object) -> tuple[int, bytes]:
        raise TimeoutError("timed out")

    with pytest.raises(ModelTimeoutError):
        OllamaProvider(transport=_timeout_transport).generate(req)

    def _rate_limit_transport(*_: object) -> tuple[int, bytes]:
        return 429, b"too many requests"

    with pytest.raises(ModelRateLimitError):
        OllamaProvider(transport=_rate_limit_transport).generate(req)

    def _server_err_transport(*_: object) -> tuple[int, bytes]:
        return 503, b"service unavailable"

    with pytest.raises(ModelUnavailableError):
        OllamaProvider(transport=_server_err_transport).generate(req)

    def _url_err_transport(*_: object) -> tuple[int, bytes]:
        raise urllib.error.URLError("connection refused")

    with pytest.raises(ModelUnavailableError):
        OllamaProvider(transport=_url_err_transport).generate(req)

    def _bad_req_transport(*_: object) -> tuple[int, bytes]:
        return 400, f"bad api_key={SECRET_TOKEN}".encode()

    with pytest.raises(ModelProviderError) as exc_info:
        OllamaProvider(transport=_bad_req_transport).generate(req)
    assert SECRET_TOKEN not in str(exc_info.value)


def test_openai_compatible_provider_chat_env_key_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    monkeypatch.setenv("FREEMODEL_IN_API_KEY", "fm_test_secret_key_12345")

    def _ok_transport(
        method: str,
        url: str,
        body: bytes | None,
        headers: dict[str, str],
        timeout: float,
    ) -> tuple[int, bytes]:
        captured["method"] = method
        captured["url"] = url
        captured["headers"] = headers
        captured["timeout"] = timeout
        captured["payload"] = json.loads(body.decode("utf-8")) if body else None
        if method == "GET" and url.endswith("/models"):
            return 200, b'{"data":[{"id":"deepseek-v4.1-flash-1017"}]}'
        return (
            200,
            json.dumps(
                {
                    "id": "chatcmpl-1",
                    "model": "deepseek-v4.1-flash-1017",
                    "choices": [
                        {
                            "message": {"role": "assistant", "content": "remote reply"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 4},
                }
            ).encode("utf-8"),
        )

    provider = OpenAICompatibleProvider(
        base_url="https://freemodel.in/v1/",
        api_key_env="FREEMODEL_IN_API_KEY",
        provider_name="freemodel",
        transport=_ok_transport,
    )
    assert isinstance(provider, ModelProvider)
    assert provider.capabilities().is_local is False
    assert provider.health_check() is True
    assert captured["url"] == "https://freemodel.in/v1/models"
    assert captured["headers"]["Authorization"] == "Bearer fm_test_secret_key_12345"  # type: ignore[index]

    req = ModelRequest(
        messages=(
            ChatMessage(role="system", content="Be brief."),
            ChatMessage(role="user", content="Hi"),
        ),
        config=ModelConfig(
            provider="freemodel",
            model="deepseek-v4.1-flash-1017",
            timeout_seconds=15.0,
        ),
        correlation_id="corr-fm",
    )
    resp = provider.generate(req)
    assert resp.text == "remote reply"
    assert resp.provider == "freemodel"
    assert resp.model == "deepseek-v4.1-flash-1017"
    assert resp.usage.prompt_tokens == 10
    assert resp.usage.completion_tokens == 4
    assert resp.usage.total_tokens == 14
    assert captured["url"] == "https://freemodel.in/v1/chat/completions"
    assert captured["timeout"] == 15.0
    assert captured["headers"]["X-Correlation-ID"] == "corr-fm"  # type: ignore[index]
    assert captured["payload"]["model"] == "deepseek-v4.1-flash-1017"  # type: ignore[index]

    with pytest.raises(ValueError):
        OpenAICompatibleProvider(base_url="ftp://invalid")

    def _timeout_transport(*_: object) -> tuple[int, bytes]:
        raise TimeoutError("timed out")

    with pytest.raises(ModelTimeoutError):
        OpenAICompatibleProvider(
            base_url="https://freemodel.in/v1",
            transport=_timeout_transport,
        ).generate(req)

    def _rate_limit_transport(*_: object) -> tuple[int, bytes]:
        return 429, b"rate limit exceeded"

    with pytest.raises(ModelRateLimitError):
        OpenAICompatibleProvider(
            base_url="https://freemodel.in/v1",
            transport=_rate_limit_transport,
        ).generate(req)

    def _server_err_transport(*_: object) -> tuple[int, bytes]:
        return 502, b"bad gateway"

    with pytest.raises(ModelUnavailableError):
        OpenAICompatibleProvider(
            base_url="https://freemodel.in/v1",
            transport=_server_err_transport,
        ).generate(req)

    def _bad_req_transport(*_: object) -> tuple[int, bytes]:
        return 401, f"invalid api_key={SECRET_TOKEN}".encode()

    with pytest.raises(ModelProviderError) as exc_info:
        OpenAICompatibleProvider(
            base_url="https://freemodel.in/v1",
            transport=_bad_req_transport,
        ).generate(req)
    assert SECRET_TOKEN not in str(exc_info.value)


def test_context_window_manager_trims_and_preserves_system_and_memory() -> None:
    mgr = ContextWindowManager()
    messages = [
        ChatMessage(role="system", content="System instruction."),
        ChatMessage(role="user", content="A" * 40),
        ChatMessage(role="assistant", content="B" * 40),
        ChatMessage(role="user", content="Latest short question"),
    ]
    prepared = mgr.prepare_messages(
        messages,
        max_input_tokens=30,
        memory_snippets=("User prefers Persian.",),
    )
    roles = [m.role for m in prepared]
    assert roles[0] == "system"
    assert any("User prefers Persian." in m.content for m in prepared if m.role == "system")
    assert prepared[-1].content == "Latest short question"

    with pytest.raises(ModelContextLimitError):
        mgr.prepare_messages(messages, max_input_tokens=15, strict=True)

    assert mgr.enforce_output_limit("x" * 100, max_output_tokens=5) == "x" * 20


def test_agent_router_fallback_and_usage_tracking() -> None:
    primary_cfg = ModelConfig(provider="primary", model="m-primary")
    fallback_cfg = ModelConfig(provider="backup", model="m-backup")
    default_cfg = ModelConfig(provider="backup", model="m-default")

    failing_provider = MockProvider(
        provider_name="primary",
        handler=lambda _: ModelTimeoutError(f"timeout with token={SECRET_TOKEN}"),
    )
    backup_provider = MockProvider(
        provider_name="backup",
        response_text="recovered from backup",
    )

    registry = ProviderRegistry([failing_provider, backup_provider])
    router = AgentModelRouter(default_config=default_cfg)
    router.set_agent_config("agent-1", primary_cfg, fallbacks=(fallback_cfg,))

    usage_tracker = ModelUsageTracker()
    gateway = ModelGateway(
        registry=registry,
        router=router,
        usage_tracker=usage_tracker,
    )

    resp = gateway.generate_for_agent(
        "agent-1",
        [ChatMessage(role="user", content="hello")],
        correlation_id="corr-fb",
    )
    assert resp.text == "recovered from backup"
    assert resp.provider == "backup"
    assert len(failing_provider.calls) == 1
    assert len(backup_provider.calls) == 1

    snap = usage_tracker.snapshot()
    assert snap["total_calls"] == 2
    assert snap["total_errors"] == 1

    # All failing providers redact secrets in aggregated error
    bad_only_router = AgentModelRouter(default_config=primary_cfg)
    bad_gateway = ModelGateway(registry=registry, router=bad_only_router)
    with pytest.raises(ModelUnavailableError) as exc_info:
        bad_gateway.generate_for_agent("agent-x", [ChatMessage(role="user", content="hi")])
    assert SECRET_TOKEN not in str(exc_info.value)


def test_budget_tracker_enforces_token_request_and_cost_limits() -> None:
    provider = MockProvider(provider_name="paid", response_text="ok answer")
    cfg = ModelConfig(provider="paid", model="gpt-x")
    registry = ProviderRegistry([provider])
    router = AgentModelRouter(default_config=cfg)
    budget = BudgetTracker(
        global_limit=BudgetLimit(max_requests=2, max_tokens=500, max_cost_usd=0.05),
        pricing_by_model={
            ("paid", "gpt-x"): ModelPricing(input_per_1k_usd=1.0, output_per_1k_usd=2.0)
        },
    )
    budget.set_agent_limit("agent-cap", BudgetLimit(max_requests=1))

    gateway = ModelGateway(registry=registry, router=router, budget_tracker=budget)

    gateway.generate_for_agent("agent-cap", [ChatMessage(role="user", content="first")])
    with pytest.raises(ModelBudgetExceededError):
        gateway.generate_for_agent("agent-cap", [ChatMessage(role="user", content="second")])

    # Provider must only have been called once for agent-cap
    assert len(provider.calls) == 1
    assert budget.snapshot()["global"]["requests"] == 1
