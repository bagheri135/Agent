"""First-run graphical setup API for bootstrapping admin token and initial provider."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from agent.api.auth import SCOPE_ADMIN, ApiToken, TokenRegistry, hash_token
from agent.api.errors import ApiError
from agent.api.providers import (
    ProviderResponse,
    _get_provider_manager,
    _normalize_provider_name,
    _serialize_provider,
    _validate_base_url,
)
from agent.secrets import SecretError, SecretStore, SecretStoreUnavailableError, create_secret_store

router = APIRouter(prefix="/api/v1/setup", tags=["setup"])


class SetupStatusResponse(BaseModel):
    """Non-secret status indicating whether initial setup is complete."""

    configured: bool
    has_admin_token: bool
    has_provider: bool
    provider_count: int


class InitialProviderPayload(BaseModel):
    """Optional first provider configured during first-run setup."""

    name: str = Field(..., min_length=1, max_length=64)
    base_url: str = Field(..., min_length=1, max_length=500)
    model: str = Field(..., min_length=1, max_length=200)
    api_key: str | None = Field(default=None, max_length=1000)
    is_local: bool = False


class SetupInitializeRequest(BaseModel):
    """Payload for one-time initial platform bootstrap."""

    admin_token: str | None = Field(default=None, min_length=8, max_length=256)
    provider: InitialProviderPayload | None = None


class SetupInitializeResponse(BaseModel):
    """Outcome of one-time setup initialization."""

    configured: bool
    admin_token: str
    provider: ProviderResponse | None = None


def _is_token_registry_configured(request: Request) -> bool:
    registry = getattr(request.app.state, "token_registry", None)
    if not isinstance(registry, TokenRegistry):
        return False
    return bool(getattr(registry, "_tokens", ()))


def _persist_env_admin_token(env_path: Path, token: str) -> None:
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
        updated = False
        new_lines: list[str] = []
        for line in lines:
            if line.strip().startswith("AGENT_ADMIN_TOKEN="):
                new_lines.append(f"AGENT_ADMIN_TOKEN={token}")
                updated = True
            else:
                new_lines.append(line)
        if not updated:
            new_lines.append(f"AGENT_ADMIN_TOKEN={token}")
        env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    else:
        env_path.write_text(f"AGENT_ADMIN_TOKEN={token}\n", encoding="utf-8")


def _optional_secret_store(request: Request) -> SecretStore | None:
    configured = getattr(request.app.state, "secret_store", None)
    if isinstance(configured, SecretStore):
        return configured
    return None


@router.get("/status", response_model=SetupStatusResponse)
def get_setup_status(request: Request) -> SetupStatusResponse:
    """Return whether initial setup has been completed (never exposes secrets)."""
    has_token = _is_token_registry_configured(request)
    manager = _get_provider_manager(request)
    provider_count = len(manager.list_records())
    return SetupStatusResponse(
        configured=has_token,
        has_admin_token=has_token,
        has_provider=provider_count > 0,
        provider_count=provider_count,
    )


@router.post("/initialize", response_model=SetupInitializeResponse)
def initialize_setup(
    payload: SetupInitializeRequest,
    request: Request,
    existing_store: Annotated[SecretStore | None, Depends(_optional_secret_store)],
) -> SetupInitializeResponse:
    """Complete one-time initial setup when no admin token is configured yet."""
    if _is_token_registry_configured(request):
        raise ApiError(
            status_code=409,
            code="setup_already_completed",
            message="Initial setup has already been completed.",
        )

    raw_token = (
        payload.admin_token.strip()
        if payload.admin_token and payload.admin_token.strip()
        else secrets.token_hex(24)
    )
    if len(raw_token) < 8:
        raise ApiError(
            status_code=422,
            code="validation_error",
            message="admin_token must be at least 8 characters.",
        )

    provider_response: ProviderResponse | None = None
    if payload.provider is not None:
        normalized_name = _normalize_provider_name(payload.provider.name)
        base_url = _validate_base_url(payload.provider.base_url)
        model = payload.provider.model.strip()
        if not model:
            raise ApiError(
                status_code=422,
                code="validation_error",
                message="model must be a non-empty string.",
            )
        store = existing_store
        if store is None:
            try:
                store = create_secret_store()
            except SecretStoreUnavailableError:
                raise ApiError(
                    status_code=503,
                    code="secret_store_unavailable",
                    message="OS credential store is unavailable.",
                ) from None
            request.app.state.secret_store = store
        manager = _get_provider_manager(request)
        try:
            record = manager.upsert(
                name=normalized_name,
                base_url=base_url,
                model=model,
                is_local=payload.provider.is_local,
                secret_store=store,
                api_key=payload.provider.api_key,
            )
        except SecretError:
            raise ApiError(
                status_code=503,
                code="secret_store_unavailable",
                message="Failed to access OS credential store.",
            ) from None
        provider_response = _serialize_provider(record, store)

    env_path = getattr(request.app.state, "setup_env_path", None)
    if isinstance(env_path, Path):
        _persist_env_admin_token(env_path, raw_token)

    request.app.state.token_registry = TokenRegistry(
        [
            ApiToken(
                actor_id="admin",
                token_sha256=hash_token(raw_token),
                scopes=frozenset({SCOPE_ADMIN}),
            )
        ]
    )
    return SetupInitializeResponse(
        configured=True,
        admin_token=raw_token,
        provider=provider_response,
    )
