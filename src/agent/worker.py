"""Local in-process Worker management: identity, lifecycle, and capacity."""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import Condition, RLock
from typing import Any, Literal
from uuid import UUID, uuid4

WorkerState = Literal["starting", "registering", "ready", "draining", "stopped"]

_ALLOWED_TRANSITIONS = {
    ("starting", "registering"),
    ("registering", "ready"),
    ("ready", "draining"),
    ("draining", "stopped"),
}


class WorkerError(Exception):
    """Base class for Worker domain errors."""


class WorkerValidationError(WorkerError, ValueError):
    """Raised when a Worker registration or identifier is invalid."""


class WorkerNotFoundError(WorkerError):
    """Raised when a Worker is not registered."""


class InvalidWorkerTransitionError(WorkerError):
    """Raised when a Worker state transition is not allowed."""


class WorkerUnavailableError(WorkerError):
    """Raised when no ready Worker with free capacity can accept work."""


class WorkerDrainTimeoutError(WorkerError, TimeoutError):
    """Raised when graceful shutdown did not drain before its deadline."""


def _validate_capacity(capacity: object) -> int:
    if not isinstance(capacity, int) or isinstance(capacity, bool) or not 1 <= capacity <= 1000:
        raise WorkerValidationError("capacity must be an integer from 1 to 1000")
    return capacity


def _validate_transition(current: WorkerState, target: WorkerState) -> None:
    if current == target:
        raise InvalidWorkerTransitionError(f"Worker cannot transition from {current} to {current}")
    if (current, target) not in _ALLOWED_TRANSITIONS:
        raise InvalidWorkerTransitionError(f"invalid Worker transition {current} -> {target}")


def _uuid_or_str(value: object, field_name: str) -> UUID:
    if isinstance(value, UUID):
        return value
    if isinstance(value, str):
        try:
            return UUID(value)
        except ValueError as error:
            raise WorkerValidationError(f"{field_name} must be a UUID") from error
    raise WorkerValidationError(f"{field_name} must be a UUID")


@dataclass(slots=True)
class Worker:
    """Runtime state of one local Worker."""

    worker_id: UUID
    capacity: int
    state: WorkerState = "starting"
    occupied: int = 0
    occupied_task_ids: set[UUID] = field(default_factory=set)

    @property
    def is_ready(self) -> bool:
        return self.state == "ready"

    @property
    def is_stopped(self) -> bool:
        return self.state == "stopped"

    @property
    def free_capacity(self) -> int:
        return self.capacity - self.occupied

    @property
    def can_accept(self) -> bool:
        return self.is_ready and self.occupied < self.capacity

    def transition(self, target: WorkerState) -> None:
        """Apply one allowed lifecycle transition or fail closed."""
        _validate_transition(self.state, target)
        self.state = target


@dataclass(frozen=True, slots=True)
class WorkerAssignment:
    """One execution assignment from a Worker to a queued Task."""

    worker_id: UUID
    task_id: UUID
    runtime_result: Any


class WorkerManager:
    """Create and manage local Workers and assign queued Tasks to them.

    The manager holds Worker runtime state in memory. Assignment reserves one
    capacity slot per in-flight Runtime call and releases it when the call
    returns, regardless of the Runtime result.
    """

    def __init__(self, runtime: Any | None = None) -> None:
        self._runtime = runtime
        self._workers: dict[UUID, Worker] = {}
        self._lock = RLock()
        self._drained = Condition(self._lock)

    def register_worker(self, *, capacity: int) -> Worker:
        """Create a Worker in the ``starting`` state and register it."""
        capacity = _validate_capacity(capacity)
        worker = Worker(worker_id=uuid4(), capacity=capacity, state="starting")
        with self._lock:
            self._workers[worker.worker_id] = worker
        return worker

    def get_worker(self, worker_id: UUID | str) -> Worker:
        """Return one registered Worker by its immutable identifier."""
        identifier = _uuid_or_str(worker_id, "worker_id")
        with self._lock:
            worker = self._workers.get(identifier)
            if worker is None:
                raise WorkerNotFoundError("Worker was not found")
            return worker

    def list_workers(self) -> list[Worker]:
        """Return all registered Workers in registration order."""
        with self._lock:
            return list(self._workers.values())

    def start_worker(self, worker_id: UUID | str) -> Worker:
        """Move a ``starting`` Worker to ``registering``."""
        with self._lock:
            worker = self.get_worker(worker_id)
            worker.transition("registering")
            return worker

    def complete_registration(self, worker_id: UUID | str) -> Worker:
        """Move a ``registering`` Worker to ``ready``."""
        with self._lock:
            worker = self.get_worker(worker_id)
            worker.transition("ready")
            return worker

    def stop_worker(self, worker_id: UUID | str, *, timeout: float | None = 30.0) -> Worker:
        """Stop admission, drain active assignments, and then stop the Worker.

        A timed-out drain remains in ``draining`` state and rejects new work;
        callers may invoke this method again to continue waiting for completion.
        """
        invalid_timeout = (
            not isinstance(timeout, (int, float))
            or isinstance(timeout, bool)
            or timeout < 0
        )
        if timeout is not None and invalid_timeout:
            raise WorkerValidationError("timeout must be a non-negative number or None")
        with self._drained:
            worker = self.get_worker(worker_id)
            if worker.state == "ready":
                worker.transition("draining")
            elif worker.state != "draining":
                raise InvalidWorkerTransitionError(
                    f"Worker cannot be drained from state {worker.state}"
                )
            drained = self._drained.wait_for(lambda: worker.occupied == 0, timeout=timeout)
            if not drained:
                raise WorkerDrainTimeoutError("Worker drain timed out; Worker remains draining")
            worker.transition("stopped")
            return worker

    def _reserve_capacity(self, task_id: UUID) -> Worker:
        """Atomically select a ready Worker and reserve one capacity slot."""
        with self._lock:
            for worker in self._workers.values():
                if worker.can_accept:
                    worker.occupied_task_ids.add(task_id)
                    worker.occupied += 1
                    return worker
        raise WorkerUnavailableError("no ready Worker with free capacity")

    def assign(self, task_id: UUID | str) -> WorkerAssignment:
        """Assign one Task to the first ready Worker with a free capacity slot."""
        identifier = _uuid_or_str(task_id, "task_id")
        if self._runtime is None:
            raise WorkerUnavailableError("Worker assignment requires an AgentRuntime")
        worker = self._reserve_capacity(identifier)
        try:
            result = self._runtime.run(identifier, worker_id=worker.worker_id)
        finally:
            with self._lock:
                worker.occupied_task_ids.discard(identifier)
                worker.occupied -= 1
        return WorkerAssignment(
            worker_id=worker.worker_id,
            task_id=identifier,
            runtime_result=result,
        )
