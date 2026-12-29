"""Versioned observability metrics endpoints (p8-metrics)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from agent.api.auth import ApiPrincipal, get_current_principal
from agent.api.deps import get_session
from agent.metrics import MetricsRegistry, collect_system_metrics, render_prometheus
from agent.worker import WorkerManager

router = APIRouter(prefix="/api/v1", tags=["observability"])


class MetricsResponse(BaseModel):
    """Structured snapshot of system, queue, execution, and Worker metrics."""

    health: dict[str, Any]
    agents: dict[str, Any]
    queue: dict[str, Any]
    executions: dict[str, Any]
    workers: dict[str, Any]
    runtime: dict[str, Any]


def _get_registry(request: Request) -> MetricsRegistry | None:
    reg = getattr(request.app.state, "metrics_registry", None)
    return reg if isinstance(reg, MetricsRegistry) else None


def _get_worker_manager(request: Request) -> WorkerManager | None:
    wm = getattr(request.app.state, "worker_manager", None)
    return wm if isinstance(wm, WorkerManager) else None


@router.get("/metrics", response_model=MetricsResponse)
async def get_metrics(
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(get_current_principal)],
    session: Annotated[Session, Depends(get_session)],
) -> MetricsResponse:
    """Return execution, queue, Worker, and system health metrics as JSON."""
    _ = principal
    snapshot = collect_system_metrics(
        session=session,
        worker_manager=_get_worker_manager(request),
        registry=_get_registry(request),
    )
    return MetricsResponse(**snapshot)


@router.get(
    "/metrics/prometheus",
    response_class=PlainTextResponse,
    responses={200: {"content": {"text/plain; version=0.0.4": {}}}},
)
async def get_metrics_prometheus(
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(get_current_principal)],
    session: Annotated[Session, Depends(get_session)],
) -> PlainTextResponse:
    """Return metrics rendered in Prometheus text exposition format."""
    _ = principal
    snapshot = collect_system_metrics(
        session=session,
        worker_manager=_get_worker_manager(request),
        registry=_get_registry(request),
    )
    body = render_prometheus(snapshot)
    return PlainTextResponse(content=body, media_type="text/plain; version=0.0.4")
