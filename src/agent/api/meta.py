"""Versioned system metadata endpoint (ADR 0022)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from agent import __version__
from agent.api.auth import ApiPrincipal, get_current_principal
from agent.api.errors import API_VERSION
from agent.core.config import get_settings

router = APIRouter(prefix="/api/v1", tags=["system"])


class MetaResponse(BaseModel):
    """Versioned API metadata returned to authenticated callers."""

    service: str
    version: str
    api_version: str
    actor_id: str


@router.get("/meta", response_model=MetaResponse)
async def get_meta(
    principal: Annotated[ApiPrincipal, Depends(get_current_principal)],
) -> MetaResponse:
    """Return active service and API major version metadata."""
    settings = get_settings()
    return MetaResponse(
        service=settings.app_name,
        version=__version__,
        api_version=API_VERSION,
        actor_id=principal.actor_id,
    )
