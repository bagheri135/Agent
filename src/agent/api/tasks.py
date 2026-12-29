"""Schedule, queue, and task control endpoints (`p7-task-api`)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from agent.api.auth import SCOPE_TASKS_READ, SCOPE_TASKS_WRITE, ApiPrincipal, require_scope
from agent.api.deps import get_session
from agent.api.errors import ApiError
from agent.db.models import Agent, QueueCounter, Schedule, Task
from agent.secrets import redact

router = APIRouter(prefix="/api/v1", tags=["tasks"])

SessionDep = Annotated[Session, Depends(get_session)]
TasksReadDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_TASKS_READ))]
TasksWriteDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_TASKS_WRITE))]

ScheduleKind = Literal["interval", "cron", "one_time"]
ScheduleStatus = Literal["active", "suspended", "completed", "archived"]
TaskStatus = Literal["pending", "queued", "running", "succeeded", "failed", "cancelled"]


class ScheduleResponse(BaseModel):
    """Read model for a persistent Schedule."""

    schedule_id: str
    agent_id: str
    name: str
    task_type: str
    task_type_version: int
    input_document: Any
    schedule_kind: str
    trigger_document: dict[str, Any]
    timezone: str
    status: str
    created_at: datetime
    updated_at: datetime


class ScheduleListResponse(BaseModel):
    """Paginated list of Schedules."""

    items: list[ScheduleResponse]
    total: int
    limit: int
    offset: int


class CreateScheduleRequest(BaseModel):
    """Payload for creating a Schedule."""

    agent_id: UUID
    name: str = Field("", max_length=100)
    task_type: str = Field(..., min_length=1, max_length=200)
    task_type_version: int = Field(1, ge=1)
    input_document: Any = Field(default_factory=dict)
    schedule_kind: ScheduleKind
    trigger_document: dict[str, Any]
    timezone: str = Field("UTC", min_length=1, max_length=100)


class TaskResponse(BaseModel):
    """Read model for a durable Task."""

    task_id: str
    agent_id: str
    source_kind: str
    schedule_id: str | None
    scheduled_for: datetime | None
    task_type: str
    task_type_version: int
    input_document: Any
    priority: int
    status: str
    retry_policy: dict[str, int]
    timeout_seconds: int
    attempts_used: int
    next_attempt_at: datetime | None
    queue_seq: int | None
    output_document: Any | None
    idempotency_key: str | None
    created_at: datetime
    updated_at: datetime


class TaskListResponse(BaseModel):
    """Paginated list of Tasks."""

    items: list[TaskResponse]
    total: int
    limit: int
    offset: int


class CreateTaskRequest(BaseModel):
    """Payload for manually enqueueing a Task."""

    agent_id: UUID
    task_type: str = Field(..., min_length=1, max_length=200)
    task_type_version: int = Field(1, ge=1)
    input_document: Any = Field(default_factory=dict)
    priority: int = Field(3, ge=1, le=5)
    timeout_seconds: int = Field(60, ge=1, le=86400)
    retry_policy: dict[str, int] = Field(
        default_factory=lambda: {"max_attempts": 1, "backoff_seconds": 0}
    )


def _serialize_schedule(row: Schedule) -> ScheduleResponse:
    return ScheduleResponse(
        schedule_id=row.schedule_id,
        agent_id=row.agent_id,
        name=row.name,
        task_type=row.task_type,
        task_type_version=row.task_type_version,
        input_document=redact(row.input_document),
        schedule_kind=row.schedule_kind,
        trigger_document=row.trigger_document,
        timezone=row.timezone,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _serialize_task(row: Task) -> TaskResponse:
    return TaskResponse(
        task_id=row.task_id,
        agent_id=row.agent_id,
        source_kind=row.source_kind,
        schedule_id=row.schedule_id,
        scheduled_for=row.scheduled_for,
        task_type=row.task_type,
        task_type_version=row.task_type_version,
        input_document=redact(row.input_document),
        priority=row.priority,
        status=row.status,
        retry_policy=row.retry_policy,
        timeout_seconds=row.timeout_seconds,
        attempts_used=row.attempts_used,
        next_attempt_at=row.next_attempt_at,
        queue_seq=row.queue_seq,
        output_document=redact(row.output_document) if row.output_document is not None else None,
        idempotency_key=row.idempotency_key,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _allocate_queue_seq(session: Session) -> int:
    counter = session.get(QueueCounter, 1)
    if counter is None:
        counter = QueueCounter(counter_id=1, value=1)
        session.add(counter)
        session.flush()
        return 1
    next_value = counter.value + 1
    session.execute(
        update(QueueCounter).where(QueueCounter.counter_id == 1).values(value=next_value)
    )
    session.flush()
    return next_value


def _payload_hash(payload: CreateTaskRequest) -> str:
    canonical = json.dumps(
        payload.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Schedules
# ---------------------------------------------------------------------------


@router.get("/schedules", response_model=ScheduleListResponse)
def list_schedules(
    session: SessionDep,
    _principal: TasksReadDep,
    agent_id: Annotated[UUID | None, Query()] = None,
    schedule_status: Annotated[ScheduleStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ScheduleListResponse:
    """List persistent Schedules with optional filtering and pagination."""
    stmt = select(Schedule)
    count_stmt = select(func.count()).select_from(Schedule)
    if agent_id is not None:
        aid = str(agent_id)
        stmt = stmt.where(Schedule.agent_id == aid)
        count_stmt = count_stmt.where(Schedule.agent_id == aid)
    if schedule_status is not None:
        stmt = stmt.where(Schedule.status == schedule_status)
        count_stmt = count_stmt.where(Schedule.status == schedule_status)
    total = int(session.scalar(count_stmt) or 0)
    rows = session.scalars(
        stmt.order_by(Schedule.created_at, Schedule.schedule_id).limit(limit).offset(offset)
    ).all()
    return ScheduleListResponse(
        items=[_serialize_schedule(item) for item in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/schedules", response_model=ScheduleResponse, status_code=status.HTTP_201_CREATED)
def create_schedule(
    payload: CreateScheduleRequest,
    session: SessionDep,
    _principal: TasksWriteDep,
) -> ScheduleResponse:
    """Create a persistent Schedule for an existing non-archived Agent."""
    aid = str(payload.agent_id)
    agent = session.get(Agent, aid)
    if agent is None:
        raise ApiError(status_code=404, code="not_found", message="Agent was not found.")
    if agent.status == "archived":
        raise ApiError(
            status_code=409,
            code="agent_read_only",
            message="Cannot create a schedule for an archived Agent.",
        )
    now = datetime.now(UTC)
    row = Schedule(
        schedule_id=str(uuid4()),
        agent_id=aid,
        name=payload.name.strip(),
        task_type=payload.task_type.strip(),
        task_type_version=payload.task_type_version,
        input_document=payload.input_document,
        schedule_kind=payload.schedule_kind,
        trigger_document=payload.trigger_document,
        timezone=payload.timezone.strip(),
        status="active",
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    session.flush()
    return _serialize_schedule(row)


@router.get("/schedules/{schedule_id}", response_model=ScheduleResponse)
def get_schedule(
    schedule_id: UUID,
    session: SessionDep,
    _principal: TasksReadDep,
) -> ScheduleResponse:
    """Fetch one Schedule by ID."""
    row = session.get(Schedule, str(schedule_id))
    if row is None:
        raise ApiError(status_code=404, code="not_found", message="Schedule was not found.")
    return _serialize_schedule(row)


@router.post("/schedules/{schedule_id}/enable", response_model=ScheduleResponse)
def enable_schedule(
    schedule_id: UUID,
    session: SessionDep,
    _principal: TasksWriteDep,
) -> ScheduleResponse:
    """Activate a suspended Schedule."""
    row = session.get(Schedule, str(schedule_id))
    if row is None:
        raise ApiError(status_code=404, code="not_found", message="Schedule was not found.")
    if row.status != "suspended":
        raise ApiError(
            status_code=409,
            code="invalid_transition",
            message=f"Cannot enable schedule in state {row.status!r}.",
        )
    row.status = "active"
    row.updated_at = datetime.now(UTC)
    session.flush()
    return _serialize_schedule(row)


@router.post("/schedules/{schedule_id}/disable", response_model=ScheduleResponse)
def disable_schedule(
    schedule_id: UUID,
    session: SessionDep,
    _principal: TasksWriteDep,
) -> ScheduleResponse:
    """Suspend an active Schedule."""
    row = session.get(Schedule, str(schedule_id))
    if row is None:
        raise ApiError(status_code=404, code="not_found", message="Schedule was not found.")
    if row.status != "active":
        raise ApiError(
            status_code=409,
            code="invalid_transition",
            message=f"Cannot disable schedule in state {row.status!r}.",
        )
    row.status = "suspended"
    row.updated_at = datetime.now(UTC)
    session.flush()
    return _serialize_schedule(row)


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------


@router.get("/tasks", response_model=TaskListResponse)
def list_tasks(
    session: SessionDep,
    _principal: TasksReadDep,
    agent_id: Annotated[UUID | None, Query()] = None,
    task_status: Annotated[TaskStatus | None, Query(alias="status")] = None,
    schedule_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TaskListResponse:
    """List durable Tasks with optional filtering and pagination."""
    stmt = select(Task)
    count_stmt = select(func.count()).select_from(Task)
    if agent_id is not None:
        aid = str(agent_id)
        stmt = stmt.where(Task.agent_id == aid)
        count_stmt = count_stmt.where(Task.agent_id == aid)
    if task_status is not None:
        stmt = stmt.where(Task.status == task_status)
        count_stmt = count_stmt.where(Task.status == task_status)
    if schedule_id is not None:
        sid = str(schedule_id)
        stmt = stmt.where(Task.schedule_id == sid)
        count_stmt = count_stmt.where(Task.schedule_id == sid)
    total = int(session.scalar(count_stmt) or 0)
    rows = session.scalars(
        stmt.order_by(Task.created_at, Task.task_id).limit(limit).offset(offset)
    ).all()
    return TaskListResponse(
        items=[_serialize_task(item) for item in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def enqueue_task(
    payload: CreateTaskRequest,
    session: SessionDep,
    _principal: TasksWriteDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> TaskResponse:
    """Enqueue a manual Task with optional Idempotency-Key protection."""
    clean_key = idempotency_key.strip() if idempotency_key else None
    if clean_key is not None and len(clean_key) > 200:
        raise ApiError(
            status_code=422,
            code="validation_error",
            message="Idempotency-Key must not exceed 200 characters.",
        )
    digest = _payload_hash(payload)
    if clean_key is not None:
        existing = session.scalar(select(Task).where(Task.idempotency_key == clean_key))
        if existing is not None:
            if existing.idempotency_payload_hash != digest:
                raise ApiError(
                    status_code=409,
                    code="idempotency_conflict",
                    message="Idempotency-Key was already used with a different payload.",
                )
            return _serialize_task(existing)

    aid = str(payload.agent_id)
    agent = session.get(Agent, aid)
    if agent is None:
        raise ApiError(status_code=404, code="not_found", message="Agent was not found.")
    if agent.status != "enabled":
        raise ApiError(
            status_code=409,
            code="agent_unavailable",
            message=f"Agent in state {agent.status!r} cannot accept tasks.",
        )

    now = datetime.now(UTC)
    queue_seq = _allocate_queue_seq(session)
    row = Task(
        task_id=str(uuid4()),
        agent_id=aid,
        source_kind="manual",
        schedule_id=None,
        scheduled_for=None,
        task_type=payload.task_type.strip(),
        task_type_version=payload.task_type_version,
        input_document=payload.input_document,
        priority=payload.priority,
        status="queued",
        retry_policy=payload.retry_policy,
        timeout_seconds=payload.timeout_seconds,
        attempts_used=0,
        next_attempt_at=None,
        queue_seq=queue_seq,
        output_document=None,
        idempotency_key=clean_key,
        idempotency_payload_hash=digest if clean_key is not None else None,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    session.flush()
    return _serialize_task(row)


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: UUID,
    session: SessionDep,
    _principal: TasksReadDep,
) -> TaskResponse:
    """Fetch one Task by ID."""
    row = session.get(Task, str(task_id))
    if row is None:
        raise ApiError(status_code=404, code="not_found", message="Task was not found.")
    return _serialize_task(row)


@router.post("/tasks/{task_id}/cancel", response_model=TaskResponse)
def cancel_task(
    task_id: UUID,
    session: SessionDep,
    _principal: TasksWriteDep,
) -> TaskResponse:
    """Cancel a non-terminal Task."""
    row = session.get(Task, str(task_id))
    if row is None:
        raise ApiError(status_code=404, code="not_found", message="Task was not found.")
    if row.status in {"succeeded", "failed", "cancelled"}:
        raise ApiError(
            status_code=409,
            code="invalid_transition",
            message=f"Cannot cancel task in terminal state {row.status!r}.",
        )
    row.status = "cancelled"
    row.queue_seq = None
    row.next_attempt_at = None
    row.updated_at = datetime.now(UTC)
    session.flush()
    return _serialize_task(row)


@router.post("/tasks/{task_id}/retry", response_model=TaskResponse)
def retry_task(
    task_id: UUID,
    session: SessionDep,
    _principal: TasksWriteDep,
) -> TaskResponse:
    """Re-queue a failed Task."""
    row = session.get(Task, str(task_id))
    if row is None:
        raise ApiError(status_code=404, code="not_found", message="Task was not found.")
    if row.status != "failed":
        raise ApiError(
            status_code=409,
            code="invalid_transition",
            message=f"Cannot retry task in state {row.status!r}.",
        )
    next_seq = _allocate_queue_seq(session)
    row.status = "queued"
    row.queue_seq = next_seq
    row.next_attempt_at = None
    row.updated_at = datetime.now(UTC)
    session.flush()
    return _serialize_task(row)
