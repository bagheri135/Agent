from pathlib import Path
from threading import Barrier, Event, Lock, Thread
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from agent.db.models import Task
from agent.db.session import Database
from agent.dispatch import DispatchLayer, TaskSubmission
from agent.lifecycle import AgentLifecycleService
from agent.registry import AgentRegistry
from agent.runtime import (
    AgentRuntime,
    RuntimeResult,
    TaskHandlerRegistry,
    TaskNotFoundError,
)
from agent.worker import (
    InvalidWorkerTransitionError,
    WorkerDrainTimeoutError,
    WorkerManager,
    WorkerNotFoundError,
    WorkerUnavailableError,
    WorkerValidationError,
)

ROOT = Path(__file__).resolve().parents[1]


class EchoHandler:
    def validate_input(self, input_document: object) -> None:
        if not isinstance(input_document, dict) or not isinstance(
            input_document.get("message"), str
        ):
            raise ValueError("message is required")

    def execute(self, input_document: object) -> object:
        assert isinstance(input_document, dict)
        return {"echo": input_document["message"]}


class FailingHandler(EchoHandler):
    def execute(self, input_document: object) -> object:
        raise LookupError("private implementation detail")


class FakeBlockingRuntime:
    """Runtime fake that blocks every call until released."""

    def __init__(self) -> None:
        self.entered = Event()
        self.release = Event()

    def run(self, task_id: UUID, *, worker_id: UUID | str | None = None) -> RuntimeResult:
        self.entered.set()
        assert self.release.wait(timeout=5)
        return RuntimeResult(task_id=task_id, status="succeeded", attempts_used=1)


class FirstCallBlocksRuntime:
    """Runtime fake that blocks only the first call."""

    def __init__(self) -> None:
        self.first_entered = Event()
        self.release = Event()
        self.calls = 0

    def run(self, task_id: UUID, *, worker_id: UUID | str | None = None) -> RuntimeResult:
        if self.calls == 0:
            self.calls += 1
            self.first_entered.set()
            assert self.release.wait(timeout=5)
        return RuntimeResult(task_id=task_id, status="succeeded", attempts_used=1)


@pytest.fixture
def database(tmp_path: Path):
    path = tmp_path / "worker.db"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    db = Database(url)
    try:
        yield db
    finally:
        db.dispose()


def _enabled_agent(database: Database) -> str:
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Worker Test Agent")
        identifier = str(agent.agent_id)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(identifier)
    return identifier


def _registry(handler=None) -> TaskHandlerRegistry:
    registry = TaskHandlerRegistry()
    registry.register("example.echo", 1, handler or EchoHandler())
    return registry


def _queued_task(database: Database, agent_id: str, registry: TaskHandlerRegistry):
    with database.session_scope() as session:
        return DispatchLayer(session, registry).enqueue(
            TaskSubmission(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": "hello"},
            )
        )


def test_worker_registration_validates_capacity() -> None:
    manager = WorkerManager()
    for bad in (0, -1, 1001, "2", 1.5, True, None):
        with pytest.raises(WorkerValidationError):
            manager.register_worker(capacity=bad)
    worker = manager.register_worker(capacity=1)
    assert worker.capacity == 1
    assert isinstance(worker.worker_id, UUID)


def test_worker_lifecycle_transitions() -> None:
    manager = WorkerManager()
    worker = manager.register_worker(capacity=2)
    assert worker.state == "starting"
    with pytest.raises(InvalidWorkerTransitionError):
        worker.transition("ready")
    manager.start_worker(worker.worker_id)
    assert worker.state == "registering"
    with pytest.raises(InvalidWorkerTransitionError):
        manager.stop_worker(worker.worker_id)
    manager.complete_registration(worker.worker_id)
    assert worker.state == "ready"
    manager.stop_worker(worker.worker_id)
    assert worker.state == "stopped"
    with pytest.raises(InvalidWorkerTransitionError):
        manager.start_worker(worker.worker_id)


def test_stop_worker_drains_active_assignment_before_stopped() -> None:
    runtime = FakeBlockingRuntime()
    manager = WorkerManager(runtime=runtime)
    worker = manager.register_worker(capacity=1)
    manager.start_worker(worker.worker_id)
    manager.complete_registration(worker.worker_id)

    thread = Thread(target=lambda: manager.assign(uuid4()))
    thread.start()
    assert runtime.entered.wait(timeout=5)
    with pytest.raises(WorkerDrainTimeoutError):
        manager.stop_worker(worker.worker_id, timeout=0.01)
    assert worker.state == "draining"
    assert worker.occupied == 1
    with pytest.raises(WorkerUnavailableError):
        manager.assign(uuid4())

    runtime.release.set()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert worker.occupied == 0
    stopped = manager.stop_worker(worker.worker_id, timeout=1)
    assert stopped.state == "stopped"


def test_stop_worker_waits_for_drain_and_stops_after_runtime_returns() -> None:
    runtime = FakeBlockingRuntime()
    manager = WorkerManager(runtime=runtime)
    worker = manager.register_worker(capacity=1)
    manager.start_worker(worker.worker_id)
    manager.complete_registration(worker.worker_id)

    assignment_thread = Thread(target=lambda: manager.assign(uuid4()))
    assignment_thread.start()
    assert runtime.entered.wait(timeout=5)
    stop_result: list[object] = []

    def stop_worker() -> None:
        stop_result.append(manager.stop_worker(worker.worker_id, timeout=5))

    stop_thread = Thread(target=stop_worker)
    stop_thread.start()

    # Drain state blocks additional assignment while the original task remains in flight.
    for _ in range(100):
        if worker.state == "draining":
            break
        Event().wait(0.005)
    assert worker.state == "draining"
    with pytest.raises(WorkerUnavailableError):
        manager.assign(uuid4())

    runtime.release.set()
    assignment_thread.join(timeout=5)
    stop_thread.join(timeout=5)
    assert not assignment_thread.is_alive()
    assert not stop_thread.is_alive()
    assert worker.occupied == 0
    assert worker.state == "stopped"
    assert len(stop_result) == 1


def test_worker_lifecycle_rejects_unknown_worker() -> None:
    manager = WorkerManager()
    with pytest.raises(WorkerNotFoundError):
        manager.get_worker(uuid4())


def test_assign_without_runtime_or_ready_worker_raises() -> None:
    manager = WorkerManager()
    with pytest.raises(WorkerUnavailableError):
        manager.assign(uuid4())
    worker = manager.register_worker(capacity=1)
    with pytest.raises(WorkerUnavailableError):
        manager.assign(uuid4())
    manager.start_worker(worker.worker_id)
    with pytest.raises(WorkerUnavailableError):
        manager.assign(uuid4())


def test_stopped_worker_cannot_accept_work() -> None:
    manager = WorkerManager()
    worker = manager.register_worker(capacity=1)
    manager.start_worker(worker.worker_id)
    manager.complete_registration(worker.worker_id)
    manager.stop_worker(worker.worker_id)
    with pytest.raises(WorkerUnavailableError):
        manager.assign(uuid4())


def test_assign_reserves_and_releases_capacity() -> None:
    runtime = FakeBlockingRuntime()
    manager = WorkerManager(runtime=runtime)
    worker = manager.register_worker(capacity=1)
    manager.start_worker(worker.worker_id)
    manager.complete_registration(worker.worker_id)

    def assign_first() -> None:
        manager.assign(uuid4())

    thread = Thread(target=assign_first)
    thread.start()
    assert runtime.entered.wait(timeout=5)
    assert worker.occupied == 1
    with pytest.raises(WorkerUnavailableError):
        manager.assign(uuid4())
    runtime.release.set()
    thread.join(timeout=5)
    assert worker.occupied == 0
    assert worker.occupied_task_ids == set()


def test_assign_uses_first_ready_worker_with_free_capacity() -> None:
    runtime = FirstCallBlocksRuntime()
    manager = WorkerManager(runtime=runtime)
    first = manager.register_worker(capacity=1)
    manager.start_worker(first.worker_id)
    manager.complete_registration(first.worker_id)
    second = manager.register_worker(capacity=1)
    manager.start_worker(second.worker_id)
    manager.complete_registration(second.worker_id)

    def assign_first_task() -> None:
        manager.assign(uuid4())

    thread = Thread(target=assign_first_task)
    thread.start()
    assert runtime.first_entered.wait(timeout=5)
    assert first.occupied == 1
    assert second.occupied == 0
    assignment = manager.assign(uuid4())
    assert assignment.worker_id == second.worker_id
    runtime.release.set()
    thread.join(timeout=5)
    assert first.occupied == 0


def test_assign_releases_slot_when_task_is_missing(database) -> None:
    registry = _registry()
    with database.session_scope() as session:
        runtime = AgentRuntime(session, registry)
        manager = WorkerManager(runtime=runtime)
        worker = manager.register_worker(capacity=1)
        manager.start_worker(worker.worker_id)
        manager.complete_registration(worker.worker_id)
        with pytest.raises(TaskNotFoundError):
            manager.assign(uuid4())
        assert worker.occupied == 0


def test_assign_executes_queued_task(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry()
    queued = _queued_task(database, agent_id, registry)
    with database.session_scope() as session:
        runtime = AgentRuntime(session, registry)
        manager = WorkerManager(runtime=runtime)
        worker = manager.register_worker(capacity=1)
        manager.start_worker(worker.worker_id)
        manager.complete_registration(worker.worker_id)
        assignment = manager.assign(queued.task_id)
    assert assignment.runtime_result.status == "succeeded"
    assert assignment.worker_id == worker.worker_id
    assert worker.occupied == 0
    with database.session_scope() as session:
        task = session.get(Task, str(queued.task_id))
        assert task is not None
        assert task.status == "succeeded"
        from agent.db.models import Execution

        executions = list(
            session.scalars(select(Execution).where(Execution.task_id == str(queued.task_id)))
        )
        assert len(executions) == 1
        assert executions[0].worker_id == str(worker.worker_id)


def test_assign_releases_capacity_after_failed_execution(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry(FailingHandler())
    queued = _queued_task(database, agent_id, registry)
    with database.session_scope() as session:
        runtime = AgentRuntime(session, registry)
        manager = WorkerManager(runtime=runtime)
        worker = manager.register_worker(capacity=1)
        manager.start_worker(worker.worker_id)
        manager.complete_registration(worker.worker_id)
        assignment = manager.assign(queued.task_id)
    assert assignment.runtime_result.status == "failed"
    assert assignment.runtime_result.error_type == "LookupError"
    assert worker.occupied == 0


def test_concurrent_admission_never_exceeds_capacity() -> None:
    runtime = FakeBlockingRuntime()
    manager = WorkerManager(runtime=runtime)
    worker = manager.register_worker(capacity=1)
    manager.start_worker(worker.worker_id)
    manager.complete_registration(worker.worker_id)
    barrier = Barrier(8)
    rejected_lock = Lock()
    accepted: list[UUID] = []
    rejected: list[UUID] = []
    all_attempts_finished = Event()

    def attempt(task_id: UUID) -> None:
        barrier.wait(timeout=5)
        try:
            manager.assign(task_id)
            accepted.append(task_id)
        except WorkerUnavailableError:
            with rejected_lock:
                rejected.append(task_id)
                if len(rejected) == 7:
                    all_attempts_finished.set()

    task_ids = [uuid4() for _ in range(8)]
    threads = [Thread(target=attempt, args=(task_id,)) for task_id in task_ids]
    for thread in threads:
        thread.start()

    try:
        assert runtime.entered.wait(timeout=5)
        assert all_attempts_finished.wait(timeout=5)
        assert len(accepted) == 0
        assert len(rejected) == 7
        assert worker.occupied == 1
        assert len(worker.occupied_task_ids) == 1
    finally:
        runtime.release.set()
        for thread in threads:
            thread.join(timeout=5)

    assert all(not thread.is_alive() for thread in threads)
    assert len(accepted) == 1
    assert len(rejected) == 7
    assert worker.occupied == 0
    assert worker.occupied_task_ids == set()
