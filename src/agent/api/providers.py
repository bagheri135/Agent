"""Management API endpoints for OpenAI-compatible model providers."""

from __future__ import annotations

import re
import threading
import urllib.parse
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from agent.api.auth import SCOPE_ADMIN, SCOPE_AGENTS_READ, ApiPrincipal, require_scope
from agent.api.deps import get_secret_store
from agent.api.errors import ApiError
from agent.db.models import ModelProvider
from agent.db.session import Database
from agent.providers import (
    ChatMessage,
    HttpTransport,
    ModelConfig,
    ModelProviderError,
    ModelRequest,
    ModelResponse,
    OpenAICompatibleProvider,
    ProviderRegistry,
)
from agent.secrets import (
    SecretError,
    SecretNotFoundError,
    SecretRef,
    SecretStore,
    SecretStoreUnavailableError,
)

router = APIRouter(prefix="/api/v1/providers", tags=["providers"])

_PROVIDER_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


def _normalize_provider_name(name: str) -> str:
    normalized = name.strip().lower()
    if not _PROVIDER_NAME_PATTERN.match(normalized):
        raise ApiError(
            status_code=422,
            code="validation_error",
            message=(
                "Provider name must be 1-64 lowercase chars of letters, digits, '.', '_', or '-'."
            ),
        )
    return normalized


def _validate_base_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ApiError(
            status_code=422,
            code="validation_error",
            message="base_url must be a valid http or https URL.",
        )
    if parsed.username or parsed.password:
        raise ApiError(
            status_code=422,
            code="validation_error",
            message="base_url must not contain embedded credentials.",
        )
    return cleaned


def _secret_ref_for(provider_name: str) -> SecretRef:
    return SecretRef(f"provider.{provider_name}.api_key")


@dataclass(frozen=True, slots=True)
class ProviderRecord:
    """Non-secret metadata for a configured OpenAI-compatible provider."""

    name: str
    base_url: str
    model: str
    is_local: bool
    secret_ref_name: str
    created_at: datetime
    updated_at: datetime


def _record_from_model(row: ModelProvider) -> ProviderRecord:
    return ProviderRecord(
        name=row.name,
        base_url=row.base_url,
        model=row.model,
        is_local=row.is_local,
        secret_ref_name=row.secret_ref_name,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class OpenAICompatibleProviderManager:
    """Thread-safe registry for dynamically configured OpenAI-compatible providers."""

    def __init__(
        self,
        *,
        provider_registry: ProviderRegistry | None = None,
        transport: HttpTransport | None = None,
        database: Database | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._records: dict[str, ProviderRecord] = {}
        self._provider_registry = provider_registry
        self._transport = transport
        self._database = database

    def list_records(self) -> list[ProviderRecord]:
        if self._database is not None:
            with self._database.session_scope() as session:
                rows = session.scalars(select(ModelProvider).order_by(ModelProvider.name)).all()
                return [_record_from_model(row) for row in rows]
        with self._lock:
            return sorted(self._records.values(), key=lambda r: r.name)

    def get_record(self, name: str) -> ProviderRecord | None:
        if self._database is not None:
            with self._database.session_scope() as session:
                row = session.get(ModelProvider, name)
                return _record_from_model(row) if row is not None else None
        with self._lock:
            return self._records.get(name)

    def upsert(
        self,
        *,
        name: str,
        base_url: str,
        model: str,
        is_local: bool,
        secret_store: SecretStore,
        api_key: str | None = None,
    ) -> ProviderRecord:
        secret_ref = _secret_ref_for(name)
        resolved_key: str | None = None
        if api_key is not None and api_key.strip():
            cleaned_key = api_key.strip()
            secret_store.set(secret_ref, cleaned_key)
            resolved_key = cleaned_key
        else:
            try:
                if secret_store.exists(secret_ref):
                    resolved_key = secret_store.get(secret_ref)
            except SecretNotFoundError:
                resolved_key = None

        now = datetime.now(UTC)
        if self._database is not None:
            with self._database.session_scope() as session:
                row = session.get(ModelProvider, name)
                if row is None:
                    row = ModelProvider(
                        name=name,
                        base_url=base_url,
                        model=model,
                        is_local=is_local,
                        secret_ref_name=secret_ref.name,
                        created_at=now,
                        updated_at=now,
                    )
                    session.add(row)
                else:
                    row.base_url = base_url
                    row.model = model
                    row.is_local = is_local
                    row.updated_at = now
                session.flush()
                record = _record_from_model(row)
        else:
            with self._lock:
                existing = self._records.get(name)
                if existing is None:
                    record = ProviderRecord(
                        name=name,
                        base_url=base_url,
                        model=model,
                        is_local=is_local,
                        secret_ref_name=secret_ref.name,
                        created_at=now,
                        updated_at=now,
                    )
                else:
                    record = replace(
                        existing,
                        base_url=base_url,
                        model=model,
                        is_local=is_local,
                        updated_at=now,
                    )
                self._records[name] = record

        if self._provider_registry is not None:
            provider = OpenAICompatibleProvider(
                base_url=record.base_url,
                api_key=resolved_key,
                provider_name=record.name,
                is_local=record.is_local,
                transport=self._transport,
            )
            self._provider_registry.register(provider)

        return record

    def delete(self, *, name: str, secret_store: SecretStore) -> bool:
        if self._database is not None:
            with self._database.session_scope() as session:
                row = session.get(ModelProvider, name)
                if row is None:
                    return False
                secret_ref_name = row.secret_ref_name
                session.delete(row)
            secret_store.delete(SecretRef(secret_ref_name))
            return True
        with self._lock:
            removed = self._records.pop(name, None)
        if removed is None:
            return False
        secret_store.delete(SecretRef(removed.secret_ref_name))
        return True

    def test_connection(self, *, name: str, secret_store: SecretStore) -> bool:
        record = self.get_record(name)
        if record is None:
            raise KeyError(name)
        api_key: str | None = None
        secret_ref = SecretRef(record.secret_ref_name)
        try:
            if secret_store.exists(secret_ref):
                api_key = secret_store.get(secret_ref)
        except SecretNotFoundError:
            api_key = None
        provider = OpenAICompatibleProvider(
            base_url=record.base_url,
            api_key=api_key,
            provider_name=record.name,
            is_local=record.is_local,
            transport=self._transport,
        )
        return provider.health_check()

    def generate_chat(
        self,
        *,
        name: str,
        secret_store: SecretStore,
        prompt: str,
        system_prompt: str | None = None,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
    ) -> ModelResponse:
        record = self.get_record(name)
        if record is None:
            raise KeyError(name)
        api_key: str | None = None
        secret_ref = SecretRef(record.secret_ref_name)
        try:
            if secret_store.exists(secret_ref):
                api_key = secret_store.get(secret_ref)
        except SecretNotFoundError:
            api_key = None
        provider = OpenAICompatibleProvider(
            base_url=record.base_url,
            api_key=api_key,
            provider_name=record.name,
            is_local=record.is_local,
            transport=self._transport,
        )
        messages: list[ChatMessage] = []
        if system_prompt is not None and system_prompt.strip():
            messages.append(ChatMessage(role="system", content=system_prompt.strip()))
        messages.append(ChatMessage(role="user", content=prompt))
        resolved_model = model.strip() if model and model.strip() else record.model
        request = ModelRequest(
            messages=tuple(messages),
            config=ModelConfig(
                provider=record.name,
                model=resolved_model,
                temperature=temperature,
                max_output_tokens=max_tokens,
            ),
        )
        return provider.generate(request)


def _get_provider_manager(request: Request) -> OpenAICompatibleProviderManager:
    manager = getattr(request.app.state, "provider_manager", None)
    if not isinstance(manager, OpenAICompatibleProviderManager):
        registry = getattr(request.app.state, "provider_registry", None)
        database = getattr(request.app.state, "database", None)
        manager = OpenAICompatibleProviderManager(
            provider_registry=registry if isinstance(registry, ProviderRegistry) else None,
            database=database if isinstance(database, Database) else None,
        )
        request.app.state.provider_manager = manager
    return manager


class ProviderResponse(BaseModel):
    """Public metadata for a configured provider (never contains raw API keys)."""

    name: str
    base_url: str
    model: str
    is_local: bool
    has_api_key: bool
    secret_ref: str
    created_at: datetime
    updated_at: datetime


class ProviderListResponse(BaseModel):
    """List of configured OpenAI-compatible model providers."""

    items: list[ProviderResponse]
    total: int


class UpsertProviderRequest(BaseModel):
    """Payload for registering or updating an OpenAI-compatible provider."""

    name: str | None = Field(default=None, min_length=1, max_length=64)
    base_url: str = Field(..., min_length=1, max_length=500)
    model: str = Field(..., min_length=1, max_length=200)
    api_key: str | None = Field(default=None, max_length=1000)
    is_local: bool = False


class ProviderTestResponse(BaseModel):
    """Outcome of a provider health_check probe."""

    name: str
    healthy: bool
    status: str
    checked_at: datetime


def _serialize_provider(record: ProviderRecord, secret_store: SecretStore) -> ProviderResponse:
    has_key = False
    try:
        has_key = secret_store.exists(SecretRef(record.secret_ref_name))
    except SecretError:
        has_key = False
    return ProviderResponse(
        name=record.name,
        base_url=record.base_url,
        model=record.model,
        is_local=record.is_local,
        has_api_key=has_key,
        secret_ref=record.secret_ref_name,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _handle_secret_error(exc: SecretError) -> ApiError:
    if isinstance(exc, SecretStoreUnavailableError):
        return ApiError(
            status_code=503,
            code="secret_store_unavailable",
            message="OS credential store is unavailable.",
        )
    return ApiError(
        status_code=500,
        code="secret_store_error",
        message="Failed to access OS credential store.",
    )


@router.get("", response_model=ProviderListResponse)
def list_providers(
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(require_scope(SCOPE_AGENTS_READ))],
    secret_store: Annotated[SecretStore, Depends(get_secret_store)],
) -> ProviderListResponse:
    """List configured OpenAI-compatible providers without exposing raw API keys."""
    _ = principal
    manager = _get_provider_manager(request)
    records = manager.list_records()
    items = [_serialize_provider(record, secret_store) for record in records]
    return ProviderListResponse(items=items, total=len(items))


@router.put("/{name}", response_model=ProviderResponse)
def upsert_provider(
    name: str,
    payload: UpsertProviderRequest,
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(require_scope(SCOPE_ADMIN))],
    secret_store: Annotated[SecretStore, Depends(get_secret_store)],
) -> ProviderResponse:
    """Create or update an OpenAI-compatible provider and store its key in SecretStore."""
    _ = principal
    normalized_name = _normalize_provider_name(name)
    base_url = _validate_base_url(payload.base_url)
    model = payload.model.strip()
    if not model:
        raise ApiError(
            status_code=422,
            code="validation_error",
            message="model must be a non-empty string.",
        )
    manager = _get_provider_manager(request)
    try:
        record = manager.upsert(
            name=normalized_name,
            base_url=base_url,
            model=model,
            is_local=payload.is_local,
            secret_store=secret_store,
            api_key=payload.api_key,
        )
    except SecretError as exc:
        raise _handle_secret_error(exc) from None
    return _serialize_provider(record, secret_store)


@router.post("", response_model=ProviderResponse, status_code=status.HTTP_201_CREATED)
def create_provider(
    payload: UpsertProviderRequest,
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(require_scope(SCOPE_ADMIN))],
    secret_store: Annotated[SecretStore, Depends(get_secret_store)],
) -> ProviderResponse:
    """Register or update an OpenAI-compatible provider using name from the body."""
    if not payload.name:
        raise ApiError(
            status_code=422,
            code="validation_error",
            message="name is required.",
        )
    return upsert_provider(
        name=payload.name,
        payload=payload,
        request=request,
        principal=principal,
        secret_store=secret_store,
    )


@router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider(
    name: str,
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(require_scope(SCOPE_ADMIN))],
    secret_store: Annotated[SecretStore, Depends(get_secret_store)],
) -> Response:
    """Delete a configured provider and remove its API key from SecretStore."""
    _ = principal
    normalized_name = _normalize_provider_name(name)
    manager = _get_provider_manager(request)
    try:
        deleted = manager.delete(name=normalized_name, secret_store=secret_store)
    except SecretError as exc:
        raise _handle_secret_error(exc) from None
    if not deleted:
        raise ApiError(
            status_code=404,
            code="not_found",
            message=f"Provider '{normalized_name}' was not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{name}/test", response_model=ProviderTestResponse)
def test_provider_connection(
    name: str,
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(require_scope(SCOPE_ADMIN))],
    secret_store: Annotated[SecretStore, Depends(get_secret_store)],
) -> ProviderTestResponse:
    """Run health_check against a configured OpenAI-compatible provider."""
    _ = principal
    normalized_name = _normalize_provider_name(name)
    manager = _get_provider_manager(request)
    try:
        healthy = manager.test_connection(name=normalized_name, secret_store=secret_store)
    except KeyError:
        raise ApiError(
            status_code=404,
            code="not_found",
            message=f"Provider '{normalized_name}' was not found.",
        ) from None
    except SecretError as exc:
        raise _handle_secret_error(exc) from None
    return ProviderTestResponse(
        name=normalized_name,
        healthy=healthy,
        status="ok" if healthy else "unreachable",
        checked_at=datetime.now(UTC),
    )


class ProviderChatRequest(BaseModel):
    """Payload for sending a real prompt to a configured OpenAI-compatible provider."""

    prompt: str = Field(..., min_length=1, max_length=20000)
    system_prompt: str | None = Field(default=None, max_length=4000)
    model: str | None = Field(default=None, max_length=200)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1024, ge=1, le=8192)


class ProviderChatResponse(BaseModel):
    """Model response returned from a real generation call."""

    provider: str
    model: str
    text: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: float
    finish_reason: str


@router.post("/{name}/chat", response_model=ProviderChatResponse)
def chat_with_provider(
    name: str,
    payload: ProviderChatRequest,
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(require_scope(SCOPE_ADMIN))],
    secret_store: Annotated[SecretStore, Depends(get_secret_store)],
) -> ProviderChatResponse:
    """Send a prompt directly to a configured provider and return the model reply."""
    _ = principal
    normalized_name = _normalize_provider_name(name)
    cleaned_prompt = payload.prompt.strip()
    if not cleaned_prompt:
        raise ApiError(
            status_code=422,
            code="validation_error",
            message="prompt must be a non-empty string.",
        )
    manager = _get_provider_manager(request)
    try:
        response = manager.generate_chat(
            name=normalized_name,
            secret_store=secret_store,
            prompt=cleaned_prompt,
            system_prompt=payload.system_prompt,
            model=payload.model,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
        )
    except KeyError:
        raise ApiError(
            status_code=404,
            code="not_found",
            message=f"Provider '{normalized_name}' was not found.",
        ) from None
    except SecretError as exc:
        raise _handle_secret_error(exc) from None
    except ModelProviderError as exc:
        raise ApiError(
            status_code=502,
            code="provider_error",
            message=str(exc),
        ) from None
    return ProviderChatResponse(
        provider=response.provider,
        model=response.model,
        text=response.text,
        prompt_tokens=response.usage.prompt_tokens,
        completion_tokens=response.usage.completion_tokens,
        total_tokens=response.usage.total_tokens,
        latency_ms=response.latency_ms,
        finish_reason=response.finish_reason,
    )
