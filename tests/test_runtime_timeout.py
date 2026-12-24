from pathlib import Path
from threading import Event
from time import sleep

import pytest
from alembic import command
from alembic.config import Config

from agent.db.session import Database
from agent.dispatch import DispatchLayer, TaskSubmission
from agent.execution_control import (
    ExecutionCancelledError,
    ExecutionContext,
    ExecutionTimeoutError,
)
from agent.lifecycle import AgentLifecycleService
from agent.registry import AgentRegistry
from agent.runtime import AgentRuntime, RuntimeValidationError, TaskHandlerRegistry
from agent.worker import WorkerManager

ROOT = Path(__file__).resolve().parents[1]


class CooperativeHandler:
    def validate_input(self, input_document: object) -> None:
        assert isinstance(input_document, dict)

    def execute(self, input_document: object) -> object:
        return {"legacy": True}

    def execute_with_context(self, input_document: object, context: ExecutionContext) -> object:
        while True:
            context.check_cancelled()
            sleep(0.005)


@pytest.fixture
def database(tmp_path: Path):
    url = f"sqlite:///{(tmp_path / 'timeout.db').as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    db = Database(url)
    try:
        yield db
    finally:
        db.dispose()


def _queued(database: Database, registry: TaskHandlerRegistry):
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Timeout Test Agent")
        agent_id = str(agent.agent_id)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(agent_id)
    with database.session_scope() as session:
        task = DispatchLayer(session, registry).enqueue(
            TaskSubmission(
                agent_id=agent_id,
                task_type="timeout.test",
                task_type_version=1,
                input_document={},
            )
        )
    return task.task_id


def test_execution_context_timeout_is_distinct() -> None:
    context = ExecutionContext(timeout_seconds=0.01)
    sleep(0.02)
    assert context.timed_out
    with pytest.raises(ExecutionTimeoutError):
        context.check_cancelled()


def test_execution_context_external_cancellation() -> None:
    event = Event()
    context = ExecutionContext(cancellation_event=event)
    event.set()
    with pytest.raises(ExecutionCancelledError):
        context.check_cancelled()


def test_runtime_cooperative_timeout_schedules_retry_and_preserves_distinct_result(
    database,
) -> None:
    registry = TaskHandlerRegistry()
    registry.register("timeout.test", 1, CooperativeHandler())
    task_id = _queued(database, registry)
    with database.session_scope() as session:
        result = AgentRuntime(session, registry, timeout_seconds=0.03).run(task_id)
    assert result.status == "retry_scheduled"
    assert result.error_type == "ExecutionTimeoutError"
    assert result.error_kind == "timeout"
    assert result.retry_at is not None
    with database.session_scope() as session:
        from agent.db.models import Task

        task = session.get(Task, str(task_id))
        assert task is not None and task.status == "queued"
        assert task.next_attempt_at == result.retry_at
        assert task.output_document is None
        from agent.db.models import Execution

        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        assert execution.state == "failed"
        assert execution.error_document["error_kind"] == "timeout"
        assert execution.duration_ms >= 0


def test_runtime_cooperative_cancellation_persists_failure(database) -> None:
    registry = TaskHandlerRegistry()
    registry.register("timeout.test", 1, CooperativeHandler())
    task_id = _queued(database, registry)
    cancellation = Event()
    cancellation.set()
    with database.session_scope() as session:
        result = AgentRuntime(session, registry, cancellation_event=cancellation).run(task_id)
    assert result.status == "cancelled"
    assert result.error_type == "ExecutionCancelledError"
    with database.session_scope() as session:
        from agent.db.models import Execution

        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        assert execution.state == "cancelled"
        assert execution.error_document is None
        assert execution.cancellation_requested_at == execution.finished_at


def test_runtime_rejects_nonpositive_timeout(database) -> None:
    registry = TaskHandlerRegistry()
    registry.register("timeout.test", 1, CooperativeHandler())
    with database.session_scope() as session:
        with pytest.raises(RuntimeValidationError):
            AgentRuntime(session, registry, timeout_seconds=0)


def test_worker_releases_capacity_after_runtime_timeout(database) -> None:
    registry = TaskHandlerRegistry()
    registry.register("timeout.test", 1, CooperativeHandler())
    task_id = _queued(database, registry)
    with database.session_scope() as session:
        runtime = AgentRuntime(session, registry, timeout_seconds=0.03)
        manager = WorkerManager(runtime=runtime)
        worker = manager.register_worker(capacity=1)
        manager.start_worker(worker.worker_id)
        manager.complete_registration(worker.worker_id)
        assignment = manager.assign(task_id)
        assert assignment.runtime_result.status == "retry_scheduled"
        assert worker.occupied == 0
        assert worker.occupied_task_ids == set()


def test_worker_releases_capacity_after_runtime_cancellation(database) -> None:
    registry = TaskHandlerRegistry()
    registry.register("timeout.test", 1, CooperativeHandler())
    task_id = _queued(database, registry)
    cancellation = Event()
    cancellation.set()
    with database.session_scope() as session:
        runtime = AgentRuntime(session, registry, cancellation_event=cancellation)
        manager = WorkerManager(runtime=runtime)
        worker = manager.register_worker(capacity=1)
        manager.start_worker(worker.worker_id)
        manager.complete_registration(worker.worker_id)
        assignment = manager.assign(task_id)
        assert assignment.runtime_result.status == "cancelled"
        assert worker.occupied == 0
        assert worker.occupied_task_ids == set()
