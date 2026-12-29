"""Vendor-independent model provider interface, Ollama, context, fallback, and budget (Phase 9)."""

from __future__ import annotations

import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from agent.observability import ModelUsageTracker
from agent.secrets import redact

MessageRole = Literal["system", "user", "assistant", "tool"]
_VALID_ROLES = ("system", "user", "assistant", "tool")
_DEFAULT_OLLAMA_SCHEME = "http"
_DEFAULT_OLLAMA_HOST = "127.0.0.1"
_DEFAULT_OLLAMA_PORT = 11434


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ModelProviderError(RuntimeError):
    """Base error raised by model providers and the model gateway."""


class ModelTimeoutError(ModelProviderError):
    """Raised when a model provider request exceeds its timeout."""


class ModelRateLimitError(ModelProviderError):
    """Raised when a model provider rejects a request due to rate limiting."""


class ModelUnavailableError(ModelProviderError):
    """Raised when a model provider is unreachable or fails across all fallbacks."""


class ModelContextLimitError(ModelProviderError):
    """Raised when required messages exceed the configured input token budget."""


class ModelBudgetExceededError(ModelProviderError):
    """Raised when a request would exceed configured token, request, or cost limits."""


# ---------------------------------------------------------------------------
# p9-provider-api: Vendor-independent interface & data structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ModelCapabilities:
    """Declares capabilities supported by a model provider implementation."""

    supports_system_prompt: bool = True
    supports_streaming: bool = False
    supports_json_mode: bool = False
    is_local: bool = False


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """Normalized vendor-independent chat message."""

    role: MessageRole
    content: str
    name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.role not in _VALID_ROLES:
            raise ValueError(f"Unsupported message role: {self.role}")


@dataclass(frozen=True, slots=True)
class ModelConfig:
    """Per-model execution configuration independent of any vendor SDK."""

    provider: str
    model: str
    temperature: float = 0.7
    max_input_tokens: int = 4096
    max_output_tokens: int = 1024
    timeout_seconds: float = 30.0
    top_p: float | None = None
    stop: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.provider.strip():
            raise ValueError("provider must not be empty")
        if not self.model.strip():
            raise ValueError("model must not be empty")
        if not (0.0 <= self.temperature <= 2.0):
            raise ValueError("temperature must be between 0.0 and 2.0")
        if self.max_input_tokens < 1:
            raise ValueError("max_input_tokens must be >= 1")
        if self.max_output_tokens < 1:
            raise ValueError("max_output_tokens must be >= 1")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be > 0")
        if self.top_p is not None and not (0.0 < self.top_p <= 1.0):
            raise ValueError("top_p must be in (0.0, 1.0]")


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Normalized token counts reported or estimated for a single generation call."""

    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass(frozen=True, slots=True)
class ModelRequest:
    """Normalized request passed to a ModelProvider."""

    messages: tuple[ChatMessage, ...]
    config: ModelConfig
    correlation_id: str | None = None


@dataclass(frozen=True, slots=True)
class ModelResponse:
    """Normalized response returned by a ModelProvider."""

    text: str
    provider: str
    model: str
    usage: TokenUsage = field(default_factory=TokenUsage)
    finish_reason: str = "stop"
    latency_ms: float = 0.0
    raw: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class ModelProvider(Protocol):
    """Vendor-independent contract implemented by local and remote model providers."""

    @property
    def name(self) -> str: ...

    def capabilities(self) -> ModelCapabilities: ...

    def generate(self, request: ModelRequest) -> ModelResponse: ...

    def health_check(self) -> bool: ...


class ProviderRegistry:
    """Registry mapping provider names to ModelProvider instances."""

    def __init__(self, providers: Sequence[ModelProvider] = ()) -> None:
        self._lock = threading.Lock()
        self._providers: dict[str, ModelProvider] = {}
        for provider in providers:
            self.register(provider)

    def register(self, provider: ModelProvider) -> None:
        key = provider.name.strip().lower()
        if not key:
            raise ValueError("Provider name must not be empty")
        with self._lock:
            self._providers[key] = provider

    def get(self, name: str) -> ModelProvider:
        key = name.strip().lower()
        with self._lock:
            provider = self._providers.get(key)
        if provider is None:
            raise KeyError(f"Model provider '{name}' is not registered.")
        return provider

    def list_names(self) -> list[str]:
        with self._lock:
            return sorted(self._providers.keys())


# ---------------------------------------------------------------------------
# p9-ollama: Local Ollama Provider (stdlib HTTP, injectable transport)
# ---------------------------------------------------------------------------


HttpTransport = Callable[[str, str, bytes | None, dict[str, str], float], tuple[int, bytes]]


def _default_http_transport(
    method: str,
    url: str,
    body: bytes | None,
    headers: dict[str, str],
    timeout_seconds: float,
) -> tuple[int, bytes]:
    req = urllib.request.Request(url=url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        payload = exc.read() if hasattr(exc, "read") else b""
        return int(exc.code), payload


class OllamaProvider:
    """Local-first Ollama model provider using the HTTP /api/chat endpoint."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        host: str = _DEFAULT_OLLAMA_HOST,
        port: int = _DEFAULT_OLLAMA_PORT,
        scheme: str = _DEFAULT_OLLAMA_SCHEME,
        provider_name: str = "ollama",
        transport: HttpTransport | None = None,
    ) -> None:
        resolved = base_url if base_url is not None else f"{scheme}://{host}:{port}"
        parsed = urllib.parse.urlparse(resolved)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"Invalid Ollama base_url: {resolved}")
        self._base_url = resolved.rstrip("/")
        self._name = provider_name
        self._transport = transport if transport is not None else _default_http_transport

    @property
    def name(self) -> str:
        return self._name

    def capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(
            supports_system_prompt=True,
            supports_streaming=False,
            supports_json_mode=True,
            is_local=True,
        )

    def _build_chat_payload(self, request: ModelRequest) -> dict[str, Any]:
        options: dict[str, Any] = {
            "temperature": request.config.temperature,
            "num_predict": request.config.max_output_tokens,
        }
        if request.config.top_p is not None:
            options["top_p"] = request.config.top_p
        if request.config.stop:
            options["stop"] = list(request.config.stop)
        if request.config.extra:
            options.update(request.config.extra)
        return {
            "model": request.config.model,
            "stream": False,
            "messages": [
                {"role": msg.role, "content": msg.content} for msg in request.messages
            ],
            "options": options,
        }

    def generate(self, request: ModelRequest) -> ModelResponse:
        url = f"{self._base_url}/api/chat"
        payload_bytes = json.dumps(self._build_chat_payload(request)).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if request.correlation_id:
            headers["X-Correlation-ID"] = request.correlation_id

        start = time.perf_counter()
        try:
            status_code, body = self._transport(
                "POST",
                url,
                payload_bytes,
                headers,
                request.config.timeout_seconds,
            )
        except TimeoutError as exc:
            raise ModelTimeoutError(f"Ollama request timed out: {exc}") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise ModelTimeoutError(f"Ollama request timed out: {exc.reason}") from exc
            raise ModelUnavailableError(f"Ollama unreachable: {redact(str(exc))}") from exc
        except OSError as exc:
            raise ModelUnavailableError(f"Ollama I/O error: {redact(str(exc))}") from exc

        latency_ms = round((time.perf_counter() - start) * 1000.0, 3)

        if status_code == 429:
            raise ModelRateLimitError("Ollama returned HTTP 429 (rate limited).")
        if status_code >= 500:
            raise ModelUnavailableError(f"Ollama returned HTTP {status_code}.")
        if status_code >= 400:
            detail = body.decode("utf-8", errors="replace")[:300]
            raise ModelProviderError(f"Ollama returned HTTP {status_code}: {redact(detail)}")

        try:
            data = json.loads(body.decode("utf-8"))
        except Exception as exc:
            raise ModelProviderError(f"Invalid JSON from Ollama: {exc}") from exc

        message = data.get("message") if isinstance(data, dict) else None
        text = str(message.get("content", "")) if isinstance(message, dict) else ""
        prompt_tokens = int(data.get("prompt_eval_count") or 0)
        completion_tokens = int(data.get("eval_count") or 0)
        finish_reason = str(data.get("done_reason") or "stop")

        return ModelResponse(
            text=text,
            provider=self._name,
            model=request.config.model,
            usage=TokenUsage(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
            finish_reason=finish_reason,
            latency_ms=latency_ms,
            raw={"model": data.get("model"), "done": data.get("done")},
        )

    def health_check(self) -> bool:
        try:
            status_code, _ = self._transport(
                "GET",
                f"{self._base_url}/api/tags",
                None,
                {},
                5.0,
            )
            return 200 <= status_code < 300
        except Exception:
            return False


# ---------------------------------------------------------------------------
# Generic OpenAI-compatible remote/local provider (e.g., FreeModel, OpenRouter, Groq)
# ---------------------------------------------------------------------------


class OpenAICompatibleProvider:
    """OpenAI-compatible /chat/completions provider using stdlib HTTP and env-based keys."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        api_key_env: str | None = None,
        provider_name: str = "openai-compatible",
        extra_headers: dict[str, str] | None = None,
        is_local: bool = False,
        transport: HttpTransport | None = None,
    ) -> None:
        parsed = urllib.parse.urlparse(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"Invalid OpenAI-compatible base_url: {base_url}")
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._api_key_env = api_key_env
        self._name = provider_name
        self._extra_headers = dict(extra_headers) if extra_headers else {}
        self._is_local = is_local
        self._transport = transport if transport is not None else _default_http_transport

    @property
    def name(self) -> str:
        return self._name

    def capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(
            supports_system_prompt=True,
            supports_streaming=False,
            supports_json_mode=True,
            is_local=self._is_local,
        )

    def _resolve_api_key(self) -> str | None:
        if self._api_key:
            return self._api_key
        if self._api_key_env:
            value = os.environ.get(self._api_key_env)
            if value:
                return value.strip()
        return None

    def _build_headers(self, *, correlation_id: str | None = None) -> dict[str, str]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        headers.update(self._extra_headers)
        token = self._resolve_api_key()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if correlation_id:
            headers["X-Correlation-ID"] = correlation_id
        return headers

    def _build_chat_payload(self, request: ModelRequest) -> dict[str, Any]:
        messages: list[dict[str, Any]] = []
        for msg in request.messages:
            entry: dict[str, Any] = {"role": msg.role, "content": msg.content}
            if msg.name:
                entry["name"] = msg.name
            messages.append(entry)
        payload: dict[str, Any] = {
            "model": request.config.model,
            "stream": False,
            "messages": messages,
            "temperature": request.config.temperature,
            "max_tokens": request.config.max_output_tokens,
        }
        if request.config.top_p is not None:
            payload["top_p"] = request.config.top_p
        if request.config.stop:
            payload["stop"] = list(request.config.stop)
        if request.config.extra:
            payload.update(request.config.extra)
        return payload

    def generate(self, request: ModelRequest) -> ModelResponse:
        url = f"{self._base_url}/chat/completions"
        payload_bytes = json.dumps(self._build_chat_payload(request)).encode("utf-8")
        headers = self._build_headers(correlation_id=request.correlation_id)

        start = time.perf_counter()
        try:
            status_code, body = self._transport(
                "POST",
                url,
                payload_bytes,
                headers,
                request.config.timeout_seconds,
            )
        except TimeoutError as exc:
            raise ModelTimeoutError(f"{self._name} request timed out: {exc}") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise ModelTimeoutError(f"{self._name} request timed out: {exc.reason}") from exc
            raise ModelUnavailableError(f"{self._name} unreachable: {redact(str(exc))}") from exc
        except OSError as exc:
            raise ModelUnavailableError(f"{self._name} I/O error: {redact(str(exc))}") from exc

        latency_ms = round((time.perf_counter() - start) * 1000.0, 3)

        if status_code == 429:
            raise ModelRateLimitError(f"{self._name} returned HTTP 429 (rate limited).")
        if status_code >= 500:
            raise ModelUnavailableError(f"{self._name} returned HTTP {status_code}.")
        if status_code >= 400:
            detail = body.decode("utf-8", errors="replace")[:300]
            raise ModelProviderError(f"{self._name} returned HTTP {status_code}: {redact(detail)}")

        try:
            data = json.loads(body.decode("utf-8"))
        except Exception as exc:
            raise ModelProviderError(f"Invalid JSON from {self._name}: {exc}") from exc

        text = ""
        finish_reason = "stop"
        if isinstance(data, dict):
            choices = data.get("choices")
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                first = choices[0]
                msg = first.get("message")
                if isinstance(msg, dict):
                    text = str(msg.get("content") or "")
                finish_reason = str(first.get("finish_reason") or "stop")
            usage_raw = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        else:
            usage_raw = {}

        prompt_tokens = int(usage_raw.get("prompt_tokens") or 0)
        completion_tokens = int(usage_raw.get("completion_tokens") or 0)

        return ModelResponse(
            text=text,
            provider=self._name,
            model=request.config.model,
            usage=TokenUsage(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
            finish_reason=finish_reason,
            latency_ms=latency_ms,
            raw={
                "id": data.get("id") if isinstance(data, dict) else None,
                "model": data.get("model") if isinstance(data, dict) else None,
            },
        )

    def health_check(self) -> bool:
        try:
            status_code, _ = self._transport(
                "GET",
                f"{self._base_url}/models",
                None,
                self._build_headers(),
                5.0,
            )
            return 200 <= status_code < 300
        except Exception:
            return False


# ---------------------------------------------------------------------------
# p9-models: Per-agent model and fallback configuration router
# ---------------------------------------------------------------------------


class AgentModelRouter:
    """Selects primary and fallback ModelConfig objects per Agent."""

    def __init__(
        self,
        default_config: ModelConfig,
        default_fallbacks: Sequence[ModelConfig] = (),
    ) -> None:
        self._lock = threading.Lock()
        self._default_config = default_config
        self._default_fallbacks = tuple(default_fallbacks)
        self._agent_configs: dict[str, tuple[ModelConfig, tuple[ModelConfig, ...]]] = {}

    def set_agent_config(
        self,
        agent_id: str,
        primary: ModelConfig,
        fallbacks: Sequence[ModelConfig] = (),
    ) -> None:
        if not agent_id.strip():
            raise ValueError("agent_id must not be empty")
        with self._lock:
            self._agent_configs[agent_id] = (primary, tuple(fallbacks))

    def remove_agent_config(self, agent_id: str) -> None:
        with self._lock:
            self._agent_configs.pop(agent_id, None)

    def get_agent_config(self, agent_id: str) -> ModelConfig:
        with self._lock:
            entry = self._agent_configs.get(agent_id)
            return entry[0] if entry is not None else self._default_config

    def get_fallback_chain(self, agent_id: str) -> tuple[ModelConfig, ...]:
        with self._lock:
            entry = self._agent_configs.get(agent_id)
            if entry is not None:
                primary, fallbacks = entry
                return (primary, *fallbacks)
            return (self._default_config, *self._default_fallbacks)


# ---------------------------------------------------------------------------
# p9-context: Context window, memory injection, and I/O limits
# ---------------------------------------------------------------------------


def estimate_tokens(text: str) -> int:
    """Estimate token count conservatively (~4 characters per token)."""
    if not text:
        return 0
    return max(1, int(math.ceil(len(text) / 4.0)))


class ContextWindowManager:
    """Enforces input/output token limits while preserving system prompts and memory."""

    def prepare_messages(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_input_tokens: int,
        memory_snippets: Sequence[str] = (),
        strict: bool = False,
    ) -> tuple[ChatMessage, ...]:
        if max_input_tokens < 1:
            raise ValueError("max_input_tokens must be >= 1")

        system_msgs: list[ChatMessage] = [m for m in messages if m.role == "system"]
        conversation: list[ChatMessage] = [m for m in messages if m.role != "system"]

        cleaned_memories = [s.strip() for s in memory_snippets if s and s.strip()]
        if cleaned_memories:
            memory_block = "Relevant memory:\n" + "\n".join(f"- {m}" for m in cleaned_memories)
            system_msgs.append(ChatMessage(role="system", content=memory_block, name="memory"))

        used_tokens = sum(estimate_tokens(m.content) for m in system_msgs)
        if used_tokens > max_input_tokens:
            if strict:
                raise ModelContextLimitError(
                    f"System/memory messages ({used_tokens} est. tokens) exceed "
                    f"max_input_tokens ({max_input_tokens})."
                )
            remaining_chars = max(4, max_input_tokens * 4)
            trimmed_system: list[ChatMessage] = []
            for msg in system_msgs:
                if remaining_chars <= 0:
                    break
                content = msg.content[:remaining_chars]
                trimmed_system.append(
                    ChatMessage(role=msg.role, content=content, name=msg.name)
                )
                remaining_chars -= len(content)
            return tuple(trimmed_system)

        kept_reversed: list[ChatMessage] = []
        for msg in reversed(conversation):
            msg_tokens = estimate_tokens(msg.content)
            if used_tokens + msg_tokens > max_input_tokens:
                if strict:
                    raise ModelContextLimitError(
                        f"Conversation ({used_tokens + msg_tokens} est. tokens) exceeds "
                        f"max_input_tokens ({max_input_tokens})."
                    )
                break
            kept_reversed.append(msg)
            used_tokens += msg_tokens

        kept_reversed.reverse()
        return tuple([*system_msgs, *kept_reversed])

    def enforce_output_limit(self, text: str, *, max_output_tokens: int) -> str:
        if max_output_tokens < 1:
            raise ValueError("max_output_tokens must be >= 1")
        max_chars = max_output_tokens * 4
        if len(text) <= max_chars:
            return text
        return text[:max_chars]


# ---------------------------------------------------------------------------
# p9-cost: Optional paid-request budget & resource control
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ModelPricing:
    """Optional per-1K-token USD pricing for paid model providers."""

    input_per_1k_usd: float = 0.0
    output_per_1k_usd: float = 0.0

    def estimate_cost(self, usage: TokenUsage) -> float:
        cost = (
            (usage.prompt_tokens / 1000.0) * self.input_per_1k_usd
            + (usage.completion_tokens / 1000.0) * self.output_per_1k_usd
        )
        return round(cost, 8)


@dataclass(frozen=True, slots=True)
class BudgetLimit:
    """Optional spending/usage caps enforced before invoking a model provider."""

    max_requests: int | None = None
    max_tokens: int | None = None
    max_cost_usd: float | None = None


class BudgetTracker:
    """Thread-safe tracker enforcing optional global and per-agent model budgets."""

    def __init__(
        self,
        *,
        global_limit: BudgetLimit | None = None,
        pricing_by_model: dict[tuple[str, str], ModelPricing] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._global_limit = global_limit
        self._agent_limits: dict[str, BudgetLimit] = {}
        self._pricing: dict[tuple[str, str], ModelPricing] = dict(pricing_by_model or {})
        self._global_requests = 0
        self._global_tokens = 0
        self._global_cost = 0.0
        self._agent_usage: dict[str, dict[str, float]] = {}

    def set_agent_limit(self, agent_id: str, limit: BudgetLimit) -> None:
        with self._lock:
            self._agent_limits[agent_id] = limit

    def set_pricing(self, provider: str, model: str, pricing: ModelPricing) -> None:
        with self._lock:
            self._pricing[(provider.strip().lower(), model.strip())] = pricing

    def _pricing_for(self, provider: str, model: str) -> ModelPricing:
        return self._pricing.get((provider.strip().lower(), model.strip()), ModelPricing())

    def _check_one(
        self,
        label: str,
        limit: BudgetLimit,
        requests_used: int,
        tokens_used: int,
        cost_used: float,
        estimated_tokens: int,
        estimated_cost: float,
    ) -> None:
        if limit.max_requests is not None and requests_used + 1 > limit.max_requests:
            raise ModelBudgetExceededError(
                f"{label} request budget exceeded ({requests_used}/{limit.max_requests})."
            )
        if limit.max_tokens is not None and tokens_used + estimated_tokens > limit.max_tokens:
            raise ModelBudgetExceededError(
                f"{label} token budget exceeded ({tokens_used + estimated_tokens}/"
                f"{limit.max_tokens})."
            )
        if limit.max_cost_usd is not None and cost_used + estimated_cost > limit.max_cost_usd:
            raise ModelBudgetExceededError(
                f"{label} cost budget exceeded ({cost_used + estimated_cost:.6f}/"
                f"{limit.max_cost_usd:.6f} USD)."
            )

    def check_budget(
        self,
        agent_id: str,
        config: ModelConfig,
        *,
        estimated_input_tokens: int = 0,
    ) -> None:
        with self._lock:
            pricing = self._pricing_for(config.provider, config.model)
            est_cost = pricing.estimate_cost(TokenUsage(prompt_tokens=estimated_input_tokens))
            if self._global_limit is not None:
                self._check_one(
                    "Global",
                    self._global_limit,
                    self._global_requests,
                    self._global_tokens,
                    self._global_cost,
                    estimated_input_tokens,
                    est_cost,
                )
            agent_limit = self._agent_limits.get(agent_id)
            if agent_limit is not None:
                usage = self._agent_usage.get(
                    agent_id, {"requests": 0.0, "tokens": 0.0, "cost": 0.0}
                )
                self._check_one(
                    f"Agent '{agent_id}'",
                    agent_limit,
                    int(usage["requests"]),
                    int(usage["tokens"]),
                    float(usage["cost"]),
                    estimated_input_tokens,
                    est_cost,
                )

    def record_usage(
        self,
        agent_id: str,
        provider: str,
        model: str,
        usage: TokenUsage,
    ) -> float:
        with self._lock:
            pricing = self._pricing_for(provider, model)
            cost = pricing.estimate_cost(usage)
            self._global_requests += 1
            self._global_tokens += usage.total_tokens
            self._global_cost = round(self._global_cost + cost, 8)
            bucket = self._agent_usage.setdefault(
                agent_id, {"requests": 0.0, "tokens": 0.0, "cost": 0.0}
            )
            bucket["requests"] += 1.0
            bucket["tokens"] += float(usage.total_tokens)
            bucket["cost"] = round(bucket["cost"] + cost, 8)
            return cost

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "global": {
                    "requests": self._global_requests,
                    "tokens": self._global_tokens,
                    "cost_usd": self._global_cost,
                },
                "by_agent": {k: dict(v) for k, v in self._agent_usage.items()},
            }


# ---------------------------------------------------------------------------
# p9-fallback: Gateway with error handling, timeout, and provider fallback
# ---------------------------------------------------------------------------


class ModelGateway:
    """Orchestrates routing, context limits, budget checks, fallback, and usage tracking."""

    def __init__(
        self,
        *,
        registry: ProviderRegistry,
        router: AgentModelRouter,
        context_manager: ContextWindowManager | None = None,
        budget_tracker: BudgetTracker | None = None,
        usage_tracker: ModelUsageTracker | None = None,
    ) -> None:
        self._registry = registry
        self._router = router
        self._context = context_manager if context_manager is not None else ContextWindowManager()
        self._budget = budget_tracker
        self._usage = usage_tracker

    def generate_for_agent(
        self,
        agent_id: str,
        messages: Sequence[ChatMessage],
        *,
        memory_snippets: Sequence[str] = (),
        correlation_id: str | None = None,
        strict_context: bool = False,
    ) -> ModelResponse:
        chain = self._router.get_fallback_chain(agent_id)
        errors: list[str] = []

        for config in chain:
            prepared = self._context.prepare_messages(
                messages,
                max_input_tokens=config.max_input_tokens,
                memory_snippets=memory_snippets,
                strict=strict_context,
            )
            est_input = sum(estimate_tokens(m.content) for m in prepared)
            if self._budget is not None:
                self._budget.check_budget(agent_id, config, estimated_input_tokens=est_input)

            try:
                provider = self._registry.get(config.provider)
            except KeyError as exc:
                errors.append(f"{config.provider}/{config.model}: {exc}")
                continue

            request = ModelRequest(
                messages=prepared,
                config=config,
                correlation_id=correlation_id,
            )
            start = time.perf_counter()
            try:
                response = provider.generate(request)
            except (
                ModelTimeoutError,
                ModelRateLimitError,
                ModelUnavailableError,
                ModelProviderError,
            ) as exc:
                elapsed_ms = round((time.perf_counter() - start) * 1000.0, 3)
                if self._usage is not None:
                    self._usage.record(
                        provider=config.provider,
                        model=config.model,
                        duration_ms=elapsed_ms,
                        error=True,
                    )
                errors.append(f"{config.provider}/{config.model}: {redact(str(exc))}")
                continue

            trimmed_text = self._context.enforce_output_limit(
                response.text,
                max_output_tokens=config.max_output_tokens,
            )
            final_response = (
                response
                if trimmed_text == response.text
                else ModelResponse(
                    text=trimmed_text,
                    provider=response.provider,
                    model=response.model,
                    usage=response.usage,
                    finish_reason="length",
                    latency_ms=response.latency_ms,
                    raw=response.raw,
                )
            )
            if self._budget is not None:
                self._budget.record_usage(
                    agent_id,
                    final_response.provider,
                    final_response.model,
                    final_response.usage,
                )
            if self._usage is not None:
                self._usage.record(
                    provider=final_response.provider,
                    model=final_response.model,
                    prompt_tokens=final_response.usage.prompt_tokens,
                    completion_tokens=final_response.usage.completion_tokens,
                    duration_ms=final_response.latency_ms,
                    error=False,
                )
            return final_response

        joined = "; ".join(errors) if errors else "no providers configured"
        raise ModelUnavailableError(
            f"All model providers failed for agent '{agent_id}': {redact(joined)}"
        )


# ---------------------------------------------------------------------------
# Reusable MockProvider for offline testing and compatibility checks
# ---------------------------------------------------------------------------


class MockProvider:
    """Deterministic in-memory ModelProvider for testing and fallback simulation."""

    def __init__(
        self,
        *,
        provider_name: str = "mock",
        handler: Callable[[ModelRequest], ModelResponse | Exception] | None = None,
        response_text: str = "mock response",
        is_local: bool = True,
        healthy: bool = True,
    ) -> None:
        self._name = provider_name
        self._handler = handler
        self._response_text = response_text
        self._is_local = is_local
        self._healthy = healthy
        self.calls: list[ModelRequest] = []

    @property
    def name(self) -> str:
        return self._name

    def capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(
            supports_system_prompt=True,
            supports_streaming=False,
            supports_json_mode=True,
            is_local=self._is_local,
        )

    def generate(self, request: ModelRequest) -> ModelResponse:
        self.calls.append(request)
        if self._handler is not None:
            result = self._handler(request)
            if isinstance(result, Exception):
                raise result
            return result
        prompt_tokens = sum(estimate_tokens(m.content) for m in request.messages)
        completion_tokens = estimate_tokens(self._response_text)
        return ModelResponse(
            text=self._response_text,
            provider=self._name,
            model=request.config.model,
            usage=TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            ),
            finish_reason="stop",
            latency_ms=1.0,
        )

    def health_check(self) -> bool:
        return self._healthy
