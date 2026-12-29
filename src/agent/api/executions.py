"""Execution history, output, and status endpoints (`p7-execution-api`)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agent.api.auth import SCOPE_EXECUTIONS_READ, ApiPrincipal, require_scope
from agent.api.deps import get_session
from agent.api.errors import ApiError
from agent.db.models import Execution, Task
from agent.secrets import redact

router = APIRouter(prefix="/api/v1/executions", tags=["executions"])

SessionDep = Annotated[Session, Depends(get_session)]
ExecutionsReadDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_EXECUTIONS_READ))]

ExecutionState = Literal["running", "succeeded", "failed", "cancelled"]


class ExecutionResponse(BaseModel):
    """Read model for one immutable Task execution attempt."""

    execution_id: str
    task_id: str
    attempt_number: int
    state: str
    worker_id: str | None
    created_at: datetime
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    error_document: dict[str, Any] | None
    cancellation_requested_at: datetime | None
    cancellation_requested_by: str | None


class ExecutionListResponse(BaseModel):
    """Paginated list of Executions."""

    items: list[ExecutionResponse]
    total: int
    limit: int
    offset: int


class ExecutionOutputResponse(BaseModel):
    """Redacted output payload for one Execution."""

    execution_id: str
    task_id: str
    state: str
    result_document: Any | None


def _serialize_execution(row: Execution) -> ExecutionResponse:
    safe_error = redact(row.error_document) if row.error_document is not None else None
    return ExecutionResponse(
        execution_id=row.execution_id,
        task_id=row.task_id,
        attempt_number=row.attempt_number,
        state=row.state,
        worker_id=row.worker_id,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        duration_ms=row.duration_ms,
        error_document=safe_error if isinstance(safe_error, dict) else None,
        cancellation_requested_at=row.cancellation_requested_at,
        cancellation_requested_by=row.cancellation_requested_by,
    )


@router.get("", response_model=ExecutionListResponse)
def list_executions(
    session: SessionDep,
    _principal: ExecutionsReadDep,
    agent_id: Annotated[UUID | None, Query()] = None,
    task_id: Annotated[UUID | None, Query()] = None,
    state: Annotated[ExecutionState | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExecutionListResponse:
    """List Execution records with optional agent, task, and state filtering."""
    stmt = select(Execution)
    count_stmt = select(func.count()).select_from(Execution)
    if agent_id is not None:
        aid = str(agent_id)
        stmt = stmt.join(Task, Task.task_id == Execution.task_id).where(Task.agent_id == aid)
        count_stmt = count_stmt.join(Task, Task.task_id == Execution.task_id).where(
            Task.agent_id == aid
        )
    if task_id is not None:
        tid = str(task_id)
        stmt = stmt.where(Execution.task_id == tid)
        count_stmt = count_stmt.where(Execution.task_id == tid)
    if state is not None:
        stmt = stmt.where(Execution.state == state)
        count_stmt = count_stmt.where(Execution.state == state)
    total = int(session.scalar(count_stmt) or 0)
    rows = session.scalars(
        stmt.order_by(Execution.created_at, Execution.execution_id).limit(limit).offset(offset)
    ).all()
    return ExecutionListResponse(
        items=[_serialize_execution(item) for item in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{execution_id}", response_model=ExecutionResponse)
def get_execution(
    execution_id: UUID,
    session: SessionDep,
    _principal: ExecutionsReadDep,
) -> ExecutionResponse:
    """Fetch one Execution record by ID."""
    row = session.get(Execution, str(execution_id))
    if row is None:
        raise ApiError(status_code=404, code="not_found", message="Execution was not found.")
    return _serialize_execution(row)


@router.get("/{execution_id}/output", response_model=ExecutionOutputResponse)
def get_execution_output(
    execution_id: UUID,
    session: SessionDep,
    _principal: ExecutionsReadDep,
) -> ExecutionOutputResponse:
    """Fetch the redacted output payload for one Execution."""
    row = session.get(Execution, str(execution_id))
    if row is None:
        raise ApiError(status_code=404, code="not_found", message="Execution was not found.")
    return ExecutionOutputResponse(
        execution_id=row.execution_id,
        task_id=row.task_id,
        state=row.state,
        result_document=redact(row.result_document) if row.result_document is not None else None,
    )
