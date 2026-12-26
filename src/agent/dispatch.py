"""Durable Task admission and queue ordering.

This layer persists work. It deliberately does not claim, execute, retry, or lease Tasks;
those transitions belong to later Worker and recovery roadmap work.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import UUID, uuid4

from sqlalchemy import insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from agent.db.models import Agent, AgentConfig, QueueCounter, Task
from agent.secrets import redact


class DispatchError(Exception):
    """Base class for durable dispatch errors."""


class DispatchValidationError(DispatchError, ValueError):
    """Raised when a Task submission violates the dispatch contract."""


class DispatchAgentUnavailableError(DispatchError):
    """Raised when the owning Agent is missing, disabled, or archived."""


class IdempotencyConflictError(DispatchError):
    """Raised when one idempotency key is reused for a different submission."""


class TaskTypeValidator(Protocol):
    """Narrow dependency on the Task type catalog, implemented in the runtime phase."""

    def validate_input(self, task_type: str, version: int, input_document: object) -> None:
        """Raise an exception unless this version and input are supported."""


@dataclass(frozen=True, slots=True)
class TaskSubmission:
    """Immutable request to admit one logical Task to the durable queue."""

    agent_id: UUID | str
    task_type: str
    task_type_version: int
    input_document: Any
    source_kind: Literal["manual", "schedule"] = "manual"
    schedule_id: UUID | str | None = None
    scheduled_for: datetime | None = None
    priority: int | None = None
    max_attempts: int | None = None
    retry_base_delay_seconds: int = 30
    retry_max_delay_seconds: int = 600
    timeout_seconds: int | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class TaskRecord:
    """Read-only Task view returned by Dispatch."""

    task_id: UUID
    agent_id: UUID
    source_kind: str
    schedule_id: UUID | None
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
    created_at: datetime
    updated_at: datetime
    idempotency_key: str | None


class DispatchLayer:
    """Admit validated Task submissions into a database-backed priority/FIFO queue.

    The caller owns the Session transaction. Enqueue and queue-sequence allocation must
    execute inside Database.session_scope() (or an equivalent transaction).
    """

    def __init__(
        self,
        session: Session,
        task_type_validator: TaskTypeValidator,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session = session
        self._task_type_validator = task_type_validator
        self._clock = clock

    def enqueue(self, submission: TaskSubmission) -> TaskRecord:
        """Validate, persist, and atomically move one Task into the queued state."""
        agent_id = _uuid(submission.agent_id, "agent_id")
        task_type = _non_empty_string(submission.task_type, "task_type", maximum=200)
        version = _integer(submission.task_type_version, "task_type_version", 1, 2**31 - 1)
        _validate_json_document(submission.input_document, max_bytes=256 * 1024)
        redact(submission.input_document, strict=True)
        try:
            self._task_type_validator.validate_input(task_type, version, submission.input_document)
        except DispatchValidationError:
            raise
        except Exception as error:
            raise DispatchValidationError("Task type or input validation failed") from error

        if not isinstance(submission.source_kind, str) or submission.source_kind not in {
            "manual",
            "schedule",
        }:
            raise DispatchValidationError("source_kind must be manual or schedule")
        schedule_id: str | None = None
        scheduled_for: datetime | None = None
        if submission.source_kind == "manual":
            if submission.schedule_id is not None or submission.scheduled_for is not None:
                raise DispatchValidationError(
                    "manual Tasks cannot include Schedule occurrence fields"
                )
        else:
            if submission.schedule_id is None or submission.scheduled_for is None:
                raise DispatchValidationError(
                    "schedule Tasks require schedule_id and scheduled_for"
                )
            schedule_id = str(_uuid(submission.schedule_id, "schedule_id"))
            scheduled_for = _utc_datetime(submission.scheduled_for, "scheduled_for")

        idempotency_key = submission.idempotency_key
        if submission.source_kind == "schedule" and idempotency_key is None:
            idempotency_key = schedule_occurrence_key(schedule_id, scheduled_for)
        if idempotency_key is not None:
            idempotency_key = _non_empty_string(idempotency_key, "idempotency_key", maximum=200)
        payload_hash = _submission_hash(
            agent_id=agent_id,
            task_type=task_type,
            version=version,
            input_document=submission.input_document,
            source_kind=submission.source_kind,
            schedule_id=schedule_id,
            scheduled_for=scheduled_for,
        )

        row = self._session.execute(
            select(Agent, AgentConfig)
            .join(AgentConfig, AgentConfig.agent_id == Agent.config_id)
            .where(Agent.agent_id == str(agent_id))
            .with_for_update(of=Agent)
        ).one_or_none()
        if row is None or row[0].status != "enabled":
            raise DispatchAgentUnavailableError("Task owner must exist and be enabled")
        agent, config = row
        defaults = config.config_document.get("task_defaults", {})
        if not isinstance(defaults, Mapping):
            raise DispatchValidationError("stored Agent task_defaults is invalid")

        priority = _integer(
            submission.priority if submission.priority is not None else defaults.get("priority", 3),
            "priority",
            1,
            5,
        )
        max_attempts = _integer(
            submission.max_attempts
            if submission.max_attempts is not None
            else defaults.get("max_attempts", 3),
            "max_attempts",
            1,
            10,
        )
        retry_base = _integer(
            submission.retry_base_delay_seconds, "retry_base_delay_seconds", 1, 600
        )
        retry_max = _integer(
            submission.retry_max_delay_seconds, "retry_max_delay_seconds", retry_base, 86400
        )
        timeout = _integer(
            submission.timeout_seconds
            if submission.timeout_seconds is not None
            else defaults.get("timeout_seconds", 300),
            "timeout_seconds",
            1,
            86400,
        )
        retry_policy = {
            "max_attempts": max_attempts,
            "retry_base_delay_seconds": retry_base,
            "retry_max_delay_seconds": retry_max,
        }

        now = datetime.now(UTC)
        task_id = uuid4()
        values = dict(
            task_id=str(task_id),
            agent_id=str(agent.agent_id),
            source_kind=submission.source_kind,
            schedule_id=schedule_id,
            scheduled_for=scheduled_for,
            task_type=task_type,
            task_type_version=version,
            input_document=submission.input_document,
            priority=priority,
            status="pending",
            retry_policy=retry_policy,
            timeout_seconds=timeout,
            attempts_used=0,
            next_attempt_at=None,
            queue_seq=None,
            output_document=None,
            idempotency_key=idempotency_key,
            idempotency_payload_hash=payload_hash if idempotency_key else None,
            created_at=now,
            updated_at=now,
        )
        persisted_task_id = str(task_id)
        if idempotency_key is not None:
            dialect = self._session.get_bind().dialect.name
            statement = sqlite_insert(Task) if dialect == "sqlite" else pg_insert(Task)
            result = self._session.execute(
                statement.values(**values)
                .on_conflict_do_nothing(
                    index_elements=[Task.idempotency_key],
                    index_where=Task.idempotency_key.is_not(None),
                )
                .returning(Task.task_id)
            )
            inserted_task_id = result.scalar_one_or_none()
            if inserted_task_id is None:
                existing = self._session.scalar(
                    select(Task).where(Task.idempotency_key == idempotency_key)
                )
                if existing is None:
                    raise DispatchError("idempotent Task conflict could not be resolved")
                if existing.idempotency_payload_hash != payload_hash:
                    raise IdempotencyConflictError(
                        "idempotency_key was already used for a different Task submission"
                    )
                return _to_record(existing)
            persisted_task_id = inserted_task_id
        else:
            self._session.execute(insert(Task).values(**values))
        queue_seq = self._allocate_queue_seq()
        result = self._session.execute(
            update(Task)
            .where(Task.task_id == persisted_task_id, Task.status == "pending")
            .values(status="queued", queue_seq=queue_seq, updated_at=now)
        )
        if result.rowcount != 1:
            raise DispatchError("Task could not be admitted to the durable queue")
        record = self._session.get(Task, persisted_task_id)
        if record is None:
            raise DispatchError("Task disappeared during queue admission")
        return _to_record(record)

    def get_task(self, task_id: UUID | str) -> TaskRecord:
        """Return one Task by its immutable identifier."""
        identifier = str(_uuid(task_id, "task_id"))
        record = self._session.get(Task, identifier)
        if record is None:
            raise DispatchValidationError("Task was not found")
        return _to_record(record)

    def list_queued(self, *, limit: int = 100) -> list[TaskRecord]:
        """List queued Tasks in priority-descending, FIFO-within-priority order."""
        limit = _integer(limit, "limit", 1, 500)
        now = self._clock()
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise DispatchValidationError("dispatch clock must return a timezone-aware datetime")
        now = now.astimezone(UTC)
        statement = (
            select(Task)
            .where(
                Task.status == "queued",
                or_(Task.next_attempt_at.is_(None), Task.next_attempt_at <= now),
            )
            .order_by(Task.priority.desc(), Task.queue_seq.asc())
            .limit(limit)
        )
        return [_to_record(item) for item in self._session.scalars(statement)]

    def _allocate_queue_seq(self) -> int:
        """Allocate a globally increasing sequence with one atomic database update."""
        result = self._session.execute(
            update(QueueCounter)
            .where(QueueCounter.counter_id == 1)
            .values(value=QueueCounter.value + 1)
            .returning(QueueCounter.value)
        )
        value = result.scalar_one_or_none()
        if value is None:
            raise DispatchError("durable queue sequence counter is missing")
        return int(value)


def _uuid(value: UUID | str, field: str) -> UUID:
    try:
        return value if isinstance(value, UUID) else UUID(value)
    except (TypeError, ValueError, AttributeError) as error:
        raise DispatchValidationError(f"{field} must be a UUID") from error


def _non_empty_string(value: object, field: str, *, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise DispatchValidationError(
            f"{field} must be a non-empty string of at most {maximum} characters"
        )
    return value


def _integer(value: object, field: str, minimum: int, maximum: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not minimum <= value <= maximum:
        raise DispatchValidationError(f"{field} must be an integer from {minimum} to {maximum}")
    return value


def _utc_datetime(value: object, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise DispatchValidationError(f"{field} must be timezone-aware")
    return value.astimezone(UTC)


def _validate_json_document(value: object, *, max_bytes: int) -> None:
    def validate(item: object) -> None:
        if item is None or isinstance(item, (str, bool, int)):
            return
        if isinstance(item, float):
            if not math.isfinite(item):
                raise DispatchValidationError("JSON numbers must be finite")
            return
        if isinstance(item, list):
            for child in item:
                validate(child)
            return
        if isinstance(item, dict):
            if any(not isinstance(key, str) for key in item):
                raise DispatchValidationError("JSON object keys must be strings")
            for child in item.values():
                validate(child)
            return
        raise DispatchValidationError("input_document must contain only JSON-compatible values")

    validate(value)
    try:
        encoded = json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as error:
        raise DispatchValidationError("input_document is not valid UTF-8 JSON") from error
    if len(encoded) > max_bytes:
        raise DispatchValidationError(f"input_document exceeds {max_bytes} UTF-8 bytes")


def _to_record(task: Task) -> TaskRecord:
    return TaskRecord(
        task_id=UUID(task.task_id),
        agent_id=UUID(task.agent_id),
        source_kind=task.source_kind,
        schedule_id=UUID(task.schedule_id) if task.schedule_id else None,
        scheduled_for=task.scheduled_for,
        task_type=task.task_type,
        task_type_version=task.task_type_version,
        input_document=task.input_document,
        priority=task.priority,
        status=task.status,
        retry_policy=dict(task.retry_policy),
        timeout_seconds=task.timeout_seconds,
        attempts_used=task.attempts_used,
        next_attempt_at=task.next_attempt_at,
        queue_seq=task.queue_seq,
        created_at=task.created_at,
        updated_at=task.updated_at,
        idempotency_key=task.idempotency_key,
    )


def schedule_occurrence_key(schedule_id: UUID | str, scheduled_for: datetime) -> str:
    """Return a stable key for one Schedule occurrence, normalized to UTC."""
    identifier = _uuid(schedule_id, "schedule_id")
    instant = _utc_datetime(scheduled_for, "scheduled_for")
    return f"schedule:{identifier}:{instant.isoformat(timespec='microseconds')}"


def _submission_hash(
    *,
    agent_id: UUID,
    task_type: str,
    version: int,
    input_document: Any,
    source_kind: str,
    schedule_id: str | None,
    scheduled_for: datetime | None,
) -> str:
    """Fingerprint immutable submission identity and payload for key-reuse safety."""
    document = {
        "agent_id": str(agent_id),
        "task_type": task_type,
        "task_type_version": version,
        "input_document": input_document,
        "source_kind": source_kind,
        "schedule_id": schedule_id,
        "scheduled_for": scheduled_for.isoformat() if scheduled_for else None,
    }
    encoded = json.dumps(
        document, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
