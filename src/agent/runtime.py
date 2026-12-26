"""Synchronous, transaction-scoped execution of one queued Task."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Event
from time import monotonic_ns
from typing import Any, Protocol
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agent.db.models import Execution, QueueCounter, Task
from agent.execution_control import (
    ExecutionCancelledError,
    ExecutionContext,
    ExecutionTimeoutError,
)
from agent.secrets import redact


class RuntimeErrorBase(Exception):
    """Base class for Task Runtime errors."""


class RuntimeValidationError(RuntimeErrorBase, ValueError):
    """Raised when a runtime contract or Task identifier is invalid."""


class TaskNotFoundError(RuntimeErrorBase):
    """Raised when the requested Task does not exist."""


class TaskNotReadyError(RuntimeErrorBase):
    """Raised when a queued Task is not yet eligible for its next attempt."""


class RetryableTaskError(RuntimeErrorBase):
    """Explicit signal that a Handler failed for a transient, retryable reason."""


class TaskStateError(RuntimeErrorBase):
    """Raised when a Task is not eligible for execution."""


class TaskTypeNotRegisteredError(RuntimeErrorBase):
    """Raised when no Handler is registered for a Task type and version."""


class DuplicateTaskHandlerError(RuntimeErrorBase):
    """Raised when a Task type/version pair is registered more than once."""


class TaskHandler(Protocol):
    """Version-specific contract implemented by each executable Task type."""

    def validate_input(self, input_document: object) -> None:
        """Raise when the supplied input does not satisfy this Handler's contract."""

    def execute(self, input_document: object) -> object:
        """Execute the Task and return a JSON-compatible output document."""


@dataclass(frozen=True, slots=True)
class HandlerKey:
    """Stable lookup key for one version of a Task type."""

    task_type: str
    version: int


class TaskHandlerRegistry:
    """In-memory, explicit registry of versioned Task Handler implementations."""

    def __init__(self) -> None:
        self._handlers: dict[HandlerKey, TaskHandler] = {}

    def register(self, task_type: str, version: int, handler: TaskHandler) -> None:
        """Register one Handler; replacement requires constructing a new Registry."""
        if not isinstance(task_type, str) or not task_type.strip() or len(task_type) > 200:
            raise RuntimeValidationError(
                "task_type must be a non-empty string of at most 200 chars"
            )
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise RuntimeValidationError("version must be a positive integer")
        if not callable(getattr(handler, "validate_input", None)) or not callable(
            getattr(handler, "execute", None)
        ):
            raise RuntimeValidationError("handler must implement validate_input and execute")
        key = HandlerKey(task_type, version)
        if key in self._handlers:
            raise DuplicateTaskHandlerError("a Handler is already registered for this type/version")
        self._handlers[key] = handler

    def resolve(self, task_type: str, version: int) -> TaskHandler:
        """Return the exact registered Handler version or fail closed."""
        try:
            return self._handlers[HandlerKey(task_type, version)]
        except KeyError as error:
            raise TaskTypeNotRegisteredError(
                "no Handler is registered for the Task type and version"
            ) from error

    def validate_input(self, task_type: str, version: int, input_document: object) -> None:
        """Implement DispatchLayer's TaskTypeValidator contract."""
        self.resolve(task_type, version).validate_input(input_document)


@dataclass(frozen=True, slots=True)
class RuntimeResult:
    """Non-persistent outcome returned to the caller for this execution attempt."""

    task_id: UUID
    status: str
    attempts_used: int
    output_document: Any | None = None
    error_type: str | None = None
    error_message: str | None = None
    error_kind: str | None = None
    retry_at: datetime | None = None
    execution_id: UUID | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None


class AgentRuntime:
    """Claim and execute one queued Task inside the caller's database transaction.

    The caller owns commit/rollback (normally Database.session_scope). The Task's
    claim, Execution history, and retry/terminal updates therefore commit atomically.
    Worker leases and crash recovery remain separate roadmap deliverables.
    """

    def __init__(
        self,
        session: Session,
        handlers: TaskHandlerRegistry,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        timeout_seconds: float | None = None,
        cancellation_event: Event | None = None,
    ) -> None:
        self._session = session
        self._handlers = handlers
        self._clock = clock
        try:
            self._execution_context = ExecutionContext(
                timeout_seconds=timeout_seconds, cancellation_event=cancellation_event
            )
        except ValueError as error:
            raise RuntimeValidationError(str(error)) from error

    def _allocate_queue_seq(self) -> int:
        """Allocate a new global FIFO sequence for a scheduled retry."""
        result = self._session.execute(
            update(QueueCounter)
            .where(QueueCounter.counter_id == 1)
            .values(value=QueueCounter.value + 1)
            .returning(QueueCounter.value)
        )
        value = result.scalar_one_or_none()
        if value is None:
            raise RuntimeErrorBase("durable queue sequence counter is missing")
        return int(value)

    def run(self, task_id: UUID | str, *, worker_id: UUID | str | None = None) -> RuntimeResult:
        """Execute one queued Task at most once through this transactional claim."""
        try:
            identifier = task_id if isinstance(task_id, UUID) else UUID(task_id)
            worker_identifier = (
                None
                if worker_id is None
                else worker_id
                if isinstance(worker_id, UUID)
                else UUID(worker_id)
            )
        except (TypeError, ValueError, AttributeError) as error:
            raise RuntimeValidationError("task_id and worker_id must be UUIDs") from error

        task = self._session.scalar(
            select(Task).where(Task.task_id == str(identifier)).with_for_update()
        )
        if task is None:
            raise TaskNotFoundError("Task was not found")
        if task.status != "queued":
            raise TaskStateError("only queued Tasks can be executed")

        now = _utc_now(self._clock)
        if task.next_attempt_at is not None and task.next_attempt_at > now:
            raise TaskNotReadyError("Task retry delay has not elapsed")
        claimed = self._session.execute(
            update(Task)
            .where(Task.task_id == str(identifier), Task.status == "queued")
            .values(
                status="running",
                queue_seq=None,
                next_attempt_at=None,
                attempts_used=Task.attempts_used + 1,
                updated_at=now,
            )
        )
        if claimed.rowcount != 1:
            raise TaskStateError("Task is no longer queued")

        self._session.flush()
        task = self._session.scalar(
            select(Task)
            .where(Task.task_id == str(identifier))
            .execution_options(populate_existing=True)
        )
        if task is None:
            raise TaskNotFoundError("Task disappeared after it was claimed")

        execution_id = uuid4()
        started_at = max(now, _utc_now(self._clock))
        monotonic_started = monotonic_ns()
        execution = Execution(
            execution_id=str(execution_id),
            task_id=str(identifier),
            attempt_number=task.attempts_used,
            state="running",
            worker_id=None if worker_identifier is None else str(worker_identifier),
            created_at=started_at,
            started_at=started_at,
            finished_at=None,
            duration_ms=None,
            result_document=None,
            error_document=None,
            cancellation_requested_at=None,
            cancellation_requested_by=None,
        )
        self._session.add(execution)
        self._session.flush()

        phase = "handler_resolution"
        try:
            handler = self._handlers.resolve(task.task_type, task.task_type_version)
            self._execution_context.check_cancelled()
            phase = "input_validation"
            handler.validate_input(task.input_document)
            phase = "execution"
            execute_with_context = getattr(handler, "execute_with_context", None)
            if callable(execute_with_context):
                output = execute_with_context(task.input_document, self._execution_context)
            else:
                output = handler.execute(task.input_document)
            self._execution_context.check_cancelled()
            phase = "output_validation"
            _validate_output(output)
            output = redact(output, strict=True)
        except Exception as error:
            finished_at = max(started_at, _utc_now(self._clock))
            duration_ms = max(0, (monotonic_ns() - monotonic_started) // 1_000_000)
            error_kind = _classify_error(error, phase=phase)
            retry_policy = task.retry_policy
            max_attempts = retry_policy["max_attempts"]
            retry_at: datetime | None = None
            if error_kind in _RETRYABLE_ERROR_KINDS and task.attempts_used < max_attempts:
                retry_number = task.attempts_used
                base_delay = retry_policy["retry_base_delay_seconds"]
                max_delay = retry_policy["retry_max_delay_seconds"]
                delay_seconds = min(base_delay * (2 ** (retry_number - 1)), max_delay)
                retry_at = finished_at + timedelta(seconds=delay_seconds)
                queue_seq = self._allocate_queue_seq()
                task.status = "queued"
                task.queue_seq = queue_seq
                task.next_attempt_at = retry_at
                status = "retry_scheduled"
                message = "Task failed with a retryable error; another attempt was scheduled"
            else:
                task.status = "failed"
                task.queue_seq = None
                task.next_attempt_at = None
                if isinstance(error, ExecutionTimeoutError):
                    status = "timed_out"
                    message = "Task Handler execution exceeded its deadline"
                elif isinstance(error, ExecutionCancelledError):
                    status = "cancelled"
                    message = "Task Handler execution was cancelled"
                else:
                    status = "failed"
                    message = "Task Handler execution failed"
            task.output_document = None
            task.updated_at = finished_at
            execution.finished_at = finished_at
            execution.duration_ms = duration_ms
            if isinstance(error, ExecutionCancelledError) and not isinstance(
                error, ExecutionTimeoutError
            ):
                execution.state = "cancelled"
                execution.cancellation_requested_at = finished_at
                execution.cancellation_requested_by = "runtime"
                execution.error_document = None
            else:
                execution.state = "failed"
                execution.error_document = redact(
                    {
                        "error_kind": error_kind,
                        "message": message,
                        "occurred_at": finished_at.isoformat(),
                        "source": _error_source(error_kind),
                    },
                    strict=True,
                )
            return RuntimeResult(
                task_id=identifier,
                status=status,
                attempts_used=task.attempts_used,
                error_type=type(error).__name__,
                error_message=message,
                error_kind=error_kind,
                retry_at=retry_at,
                execution_id=execution_id,
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=duration_ms,
            )

        finished_at = max(started_at, _utc_now(self._clock))
        duration_ms = max(0, (monotonic_ns() - monotonic_started) // 1_000_000)
        task.status = "succeeded"
        task.output_document = output
        task.updated_at = finished_at
        execution.state = "succeeded"
        execution.result_document = output
        execution.finished_at = finished_at
        execution.duration_ms = duration_ms
        return RuntimeResult(
            task_id=identifier,
            status="succeeded",
            attempts_used=task.attempts_used,
            output_document=output,
            execution_id=execution_id,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
        )


_RETRYABLE_ERROR_KINDS = frozenset({"timeout", "temporary_unavailable", "lease_expired"})


def _classify_error(error: Exception, *, phase: str) -> str:
    """Map known failures to the closed retryability catalog; unknowns fail closed."""
    if isinstance(error, ExecutionTimeoutError):
        return "timeout"
    if isinstance(error, ExecutionCancelledError):
        return "cancelled"
    if isinstance(error, TaskTypeNotRegisteredError):
        return "task_type_unknown"
    if phase == "input_validation":
        return "validation_failed"
    if phase == "output_validation":
        return "output_invalid"
    if isinstance(error, RetryableTaskError):
        return "temporary_unavailable"
    return "unclassified"


def _error_source(error_kind: str) -> str:
    if error_kind in {"validation_failed", "task_type_unknown", "output_invalid"}:
        return "validation"
    if error_kind in {"timeout", "cancelled", "lease_expired"}:
        return "system_detected"
    return "worker_reported"


def _utc_now(clock: Callable[[], datetime]) -> datetime:
    value = clock()
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise RuntimeValidationError("runtime clock must return a timezone-aware datetime")
    return value.astimezone(UTC)


def _validate_output(value: object) -> None:
    """Reject non-JSON, non-finite, oversized, or SQL-NULL outputs."""
    if value is None:
        raise RuntimeValidationError("Task output must not be null")

    def validate(item: object) -> None:
        if item is None or isinstance(item, (str, bool, int)):
            return
        if isinstance(item, float):
            if not math.isfinite(item):
                raise RuntimeValidationError("JSON numbers must be finite")
            return
        if isinstance(item, list):
            for child in item:
                validate(child)
            return
        if isinstance(item, dict):
            if any(not isinstance(key, str) for key in item):
                raise RuntimeValidationError("JSON object keys must be strings")
            for child in item.values():
                validate(child)
            return
        raise RuntimeValidationError("Task output must contain only JSON-compatible values")

    validate(value)
    try:
        encoded = json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as error:
        raise RuntimeValidationError("Task output is not valid UTF-8 JSON") from error
    if len(encoded) > 1024 * 1024:
        raise RuntimeValidationError("Task output exceeds 1048576 UTF-8 bytes")
