"""Versioned observability API endpoints for status, failures, alerts, and resources (Phase 8)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from agent.api.auth import ApiPrincipal, get_current_principal
from agent.api.deps import get_session
from agent.observability import (
    AlertManager,
    AlertSeverity,
    ModelUsageTracker,
    collect_agent_status_snapshot,
    collect_failure_report,
    collect_resource_usage,
)

router = APIRouter(prefix="/api/v1/observability", tags=["observability"])


class AgentStatusResponse(BaseModel):
    generated_at: str | None
    summary: dict[str, Any]
    agents: list[dict[str, Any]]
    running_executions: list[dict[str, Any]]


class FailureReportResponse(BaseModel):
    generated_at: str | None
    summary: dict[str, Any]
    failed_executions: list[dict[str, Any]]
    retried_tasks: list[dict[str, Any]]
    long_running_executions: dict[str, list[dict[str, Any]]]


class AlertListResponse(BaseModel):
    total: int
    events: list[dict[str, Any]]


class AlertAckResponse(BaseModel):
    event_id: str
    acknowledged: bool


class ResourceUsageResponse(BaseModel):
    captured_at: str | None
    cpu: dict[str, Any]
    memory: dict[str, Any]
    disk: dict[str, Any]
    models: dict[str, Any]


def _get_alert_manager(request: Request) -> AlertManager:
    manager = getattr(request.app.state, "alert_manager", None)
    if not isinstance(manager, AlertManager):
        manager = AlertManager()
        request.app.state.alert_manager = manager
    return manager


def _get_model_usage_tracker(request: Request) -> ModelUsageTracker:
    tracker = getattr(request.app.state, "model_usage_tracker", None)
    if not isinstance(tracker, ModelUsageTracker):
        tracker = ModelUsageTracker()
        request.app.state.model_usage_tracker = tracker
    return tracker


@router.get("/agents", response_model=AgentStatusResponse)
async def get_agents_status(
    principal: Annotated[ApiPrincipal, Depends(get_current_principal)],
    session: Annotated[Session, Depends(get_session)],
    agent_id: Annotated[str | None, Query()] = None,
    active_only: Annotated[bool, Query()] = False,
) -> AgentStatusResponse:
    """Return real-time status of Agents and running Executions."""
    _ = principal
    snapshot = collect_agent_status_snapshot(
        session,
        agent_id=agent_id,
        active_only=active_only,
    )
    return AgentStatusResponse(**snapshot)


@router.get("/failures", response_model=FailureReportResponse)
async def get_failures_report(
    principal: Annotated[ApiPrincipal, Depends(get_current_principal)],
    session: Annotated[Session, Depends(get_session)],
    long_running_threshold_ms: Annotated[int, Query(ge=0)] = 30_000,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> FailureReportResponse:
    """Return failed Executions, retried Tasks, and long-running Executions."""
    _ = principal
    report = collect_failure_report(
        session,
        long_running_threshold_ms=long_running_threshold_ms,
        limit=limit,
    )
    return FailureReportResponse(**report)


@router.get("/alerts", response_model=AlertListResponse)
async def list_alerts(
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(get_current_principal)],
    severity: Annotated[AlertSeverity | None, Query()] = None,
    acknowledged: Annotated[bool | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> AlertListResponse:
    """List recorded alert / notification events."""
    _ = principal
    manager = _get_alert_manager(request)
    events = manager.list_events(
        severity=severity,
        acknowledged=acknowledged,
        limit=limit,
    )
    return AlertListResponse(total=len(events), events=events)


@router.post("/alerts/{event_id}/acknowledge", response_model=AlertAckResponse)
async def acknowledge_alert(
    event_id: str,
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(get_current_principal)],
) -> AlertAckResponse:
    """Mark an alert notification event as acknowledged."""
    _ = principal
    manager = _get_alert_manager(request)
    if not manager.acknowledge(event_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert event '{event_id}' not found.",
        )
    return AlertAckResponse(event_id=event_id, acknowledged=True)


@router.get("/resources", response_model=ResourceUsageResponse)
async def get_resource_usage(
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(get_current_principal)],
) -> ResourceUsageResponse:
    """Return CPU, RAM, disk, and model resource usage snapshot."""
    _ = principal
    tracker = _get_model_usage_tracker(request)
    snapshot = collect_resource_usage(model_usage=tracker)
    return ResourceUsageResponse(**snapshot)
