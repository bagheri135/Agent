"""Health-check endpoints."""

from fastapi import APIRouter
from pydantic import BaseModel

from agent import __version__
from agent.core.config import get_settings

router = APIRouter(tags=["system"])


class HealthResponse(BaseModel):
    """Result of a health check."""

    status: str
    service: str
    version: str


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Report that the API is running."""
    settings = get_settings()
    return HealthResponse(status="ok", service=settings.app_name, version=__version__)
