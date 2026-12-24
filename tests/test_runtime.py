from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from agent.db.session import Database
from agent.dispatch import DispatchLayer, TaskSubmission
from agent.execution_control import ExecutionTimeoutError
from agent.lifecycle import AgentLifecycleService
from agent.registry import AgentRegistry
from agent.runtime import (
    AgentRuntime,
    DuplicateTaskHandlerError,
    RetryableTaskError,
    RuntimeValidationError,
    TaskHandlerRegistry,
    TaskNotFoundError,
    TaskNotReadyError,
    TaskStateError,
    TaskTypeNotRegisteredError,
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


class InvalidOutputHandler(EchoHandler):
    def execute(self, input_document: object) -> object:
        return {"not_json": object()}


@pytest.fixture
def database(tmp_path: Path):
    path = tmp_path / "runtime.db"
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
        agent = AgentRegistry(session).register_agent("Runtime Test Agent")
        identifier = str(agent.agent_id)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(identifier)
    return identifier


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


def _registry(handler=None) -> TaskHandlerRegistry:
    registry = TaskHandlerRegistry()
    registry.register("example.echo", 1, handler or EchoHandler())
    return registry


def test_registry_resolves_exact_type_and_version() -> None:
    registry = _registry()
    assert isinstance(registry.resolve("example.echo", 1), EchoHandler)
    with pytest.raises(TaskTypeNotRegisteredError):
        registry.resolve("example.echo", 2)


def test_registry_rejects_duplicate_and_invalid_registrations() -> None:
    registry = _registry()
    with pytest.raises(DuplicateTaskHandlerError):
        registry.register("example.echo", 1, EchoHandler())
    with pytest.raises(RuntimeValidationError):
        registry.register("example.echo", True, EchoHandler())


def test_registry_implements_dispatch_input_validation_contract() -> None:
    registry = _registry()
    registry.validate_input("example.echo", 1, {"message": "hello"})
    with pytest.raises(ValueError):
        registry.validate_input("example.echo", 1, {"message": 42})


def test_runtime_executes_queued_task_and_persists_terminal_state(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry()
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        result = AgentRuntime(session, registry).run(queued.task_id)

    assert result.status == "succeeded"
    assert result.output_document == {"echo": "hello"}
    assert result.attempts_used == 1
    with database.session_scope() as session:
        from agent.db.models import Task

        task = session.get(Task, str(queued.task_id))
        assert task is not None
        assert task.status == "succeeded"
        assert task.queue_seq is None
        assert task.attempts_used == 1
        assert task.output_document == {"echo": "hello"}
        from agent.db.models import Execution

        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        assert execution.task_id == str(queued.task_id)
        assert execution.attempt_number == 1
        assert execution.state == "succeeded"
        assert execution.result_document == {"echo": "hello"}
        assert execution.error_document is None
        assert execution.started_at <= execution.finished_at
        assert execution.duration_ms >= 0


def test_runtime_records_handler_failure_without_leaking_exception_message(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry(FailingHandler())
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        result = AgentRuntime(session, registry).run(queued.task_id)

    assert result.status == "failed"
    assert result.error_type == "LookupError"
    assert result.error_message == "Task Handler execution failed"
    with database.session_scope() as session:
        from agent.db.models import Task

        task = session.get(Task, str(queued.task_id))
        assert task is not None
        assert task.status == "failed"
        assert task.output_document is None
        assert task.attempts_used == 1
        from agent.db.models import Execution

        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        assert execution.state == "failed"
        assert execution.error_document == {
            "error_kind": "unclassified",
            "message": "Task Handler execution failed",
            "occurred_at": execution.finished_at.isoformat(),
            "source": "worker_reported",
        }
        assert "private implementation detail" not in str(execution.error_document)
        assert execution.result_document is None
        assert execution.duration_ms >= 0


def test_runtime_fails_closed_when_handler_is_missing(database) -> None:
    agent_id = _enabled_agent(database)
    dispatch_registry = _registry()
    queued = _queued_task(database, agent_id, dispatch_registry)

    with database.session_scope() as session:
        result = AgentRuntime(session, TaskHandlerRegistry()).run(queued.task_id)

    assert result.status == "failed"
    assert result.error_type == "TaskTypeNotRegisteredError"


def test_runtime_marks_invalid_output_as_failure(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry(InvalidOutputHandler())
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        result = AgentRuntime(session, registry).run(queued.task_id)

    assert result.status == "failed"
    assert result.error_type == "RuntimeValidationError"
    assert result.error_kind == "output_invalid"
    with database.session_scope() as session:
        from agent.db.models import Execution

        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        assert execution.state == "failed"
        assert execution.error_document["source"] == "validation"


def test_runtime_rejects_non_queued_and_missing_tasks(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry()
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        AgentRuntime(session, registry).run(queued.task_id)
    with database.session_scope() as session:
        with pytest.raises(TaskStateError):
            AgentRuntime(session, registry).run(queued.task_id)
        with pytest.raises(TaskNotFoundError):
            AgentRuntime(session, registry).run(uuid4())


def test_runtime_rejects_naive_clock(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry()
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        with pytest.raises(RuntimeValidationError):
            AgentRuntime(
                session,
                registry,
                clock=lambda: datetime(2026, 12, 23),
            ).run(queued.task_id)


class AlwaysRetryableHandler(EchoHandler):
    def execute(self, input_document: object) -> object:
        raise RetryableTaskError("temporary downstream outage")


def test_runtime_schedules_retry_with_exponential_backoff_and_cap(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry(AlwaysRetryableHandler())
    now = [datetime(2026, 12, 23, tzinfo=UTC)]
    with database.session_scope() as session:
        queued = DispatchLayer(session, registry).enqueue(
            TaskSubmission(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": "hello"},
                max_attempts=4,
                retry_base_delay_seconds=2,
                retry_max_delay_seconds=5,
            )
        )

    expected_delays = [2, 4, 5]
    for attempt, delay in enumerate(expected_delays, start=1):
        with database.session_scope() as session:
            result = AgentRuntime(session, registry, clock=lambda: now[0]).run(queued.task_id)
        assert result.status == "retry_scheduled"
        assert result.error_kind == "temporary_unavailable"
        assert result.attempts_used == attempt
        assert result.retry_at == now[0] + timedelta(seconds=delay)
        with database.session_scope() as session:
            from agent.db.models import Task

            task = session.get(Task, str(queued.task_id))
            assert task is not None
            assert task.status == "queued"
            assert task.queue_seq is not None
            assert queued.queue_seq is not None
            assert task.queue_seq > queued.queue_seq
            assert task.next_attempt_at == result.retry_at
            assert task.attempts_used == attempt
            assert task.output_document is None
        now[0] = result.retry_at

    with database.session_scope() as session:
        final = AgentRuntime(session, registry, clock=lambda: now[0]).run(queued.task_id)
    assert final.status == "failed"
    assert final.error_kind == "temporary_unavailable"
    assert final.attempts_used == 4
    with database.session_scope() as session:
        from agent.db.models import Task

        task = session.get(Task, str(queued.task_id))
        assert task is not None
        assert task.status == "failed"
        assert task.queue_seq is None
        assert task.next_attempt_at is None
        assert task.attempts_used == 4
        from agent.db.models import Execution

        executions = list(
            session.scalars(
                select(Execution)
                .where(Execution.task_id == str(queued.task_id))
                .order_by(Execution.attempt_number)
            )
        )
        assert [item.attempt_number for item in executions] == [1, 2, 3, 4]
        assert all(item.state == "failed" for item in executions)
        expected_kind = "temporary_unavailable"
        assert all(item.error_document["error_kind"] == expected_kind for item in executions)
        assert all(item.finished_at is not None and item.duration_ms >= 0 for item in executions)


def test_retry_is_not_executable_or_listed_before_due_time(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry(AlwaysRetryableHandler())
    now = [datetime(2026, 12, 23, tzinfo=UTC)]
    with database.session_scope() as session:
        queued = DispatchLayer(session, registry).enqueue(
            TaskSubmission(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": "hello"},
                retry_base_delay_seconds=30,
            )
        )
    with database.session_scope() as session:
        result = AgentRuntime(session, registry, clock=lambda: now[0]).run(queued.task_id)
    assert result.status == "retry_scheduled"
    assert result.retry_at == now[0] + timedelta(seconds=30)

    with database.session_scope() as session:
        dispatch = DispatchLayer(session, registry, clock=lambda: now[0])
        assert dispatch.list_queued() == []
        with pytest.raises(TaskNotReadyError):
            AgentRuntime(session, registry, clock=lambda: now[0]).run(queued.task_id)

    now[0] = result.retry_at
    with database.session_scope() as session:
        dispatch = DispatchLayer(session, registry, clock=lambda: now[0])
        assert [item.task_id for item in dispatch.list_queued()] == [queued.task_id]


def test_unknown_handler_failure_is_not_retried(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry()
    queued = _queued_task(database, agent_id, registry)
    with database.session_scope() as session:
        result = AgentRuntime(session, TaskHandlerRegistry()).run(queued.task_id)
    assert result.status == "failed"
    assert result.error_kind == "task_type_unknown"
    with database.session_scope() as session:
        from agent.db.models import Task

        task = session.get(Task, str(queued.task_id))
        assert task is not None
        assert task.status == "failed"
        assert task.attempts_used == 1
        assert task.next_attempt_at is None


class TimedOutHandler(EchoHandler):
    def execute(self, input_document: object) -> object:
        raise ExecutionTimeoutError("deadline elapsed")


def test_timeout_is_retryable_and_cancellation_is_not(database) -> None:
    agent_id = _enabled_agent(database)
    timeout_task = _queued_task(database, agent_id, _registry(TimedOutHandler()))
    with database.session_scope() as session:
        timed_out = AgentRuntime(session, _registry(TimedOutHandler())).run(timeout_task.task_id)
    assert timed_out.status == "retry_scheduled"
    assert timed_out.error_kind == "timeout"
    assert timed_out.retry_at is not None

    cancelled_task = _queued_task(database, agent_id, _registry())
    from agent.execution_control import ExecutionCancelledError

    class CancelledHandler(EchoHandler):
        def execute(self, input_document: object) -> object:
            raise ExecutionCancelledError("cancelled")

    with database.session_scope() as session:
        cancelled = AgentRuntime(session, _registry(CancelledHandler())).run(cancelled_task.task_id)
    assert cancelled.status == "cancelled"
    assert cancelled.error_kind == "cancelled"
    assert cancelled.retry_at is None
    with database.session_scope() as session:
        from agent.db.models import Task

        task = session.get(Task, str(cancelled_task.task_id))
        assert task is not None
        assert task.status == "failed"
        assert task.next_attempt_at is None
        from agent.db.models import Execution

        execution = session.get(Execution, str(cancelled.execution_id))
        assert execution is not None
        assert execution.state == "cancelled"
        assert execution.error_document is None
        assert execution.result_document is None
        assert execution.cancellation_requested_at == execution.finished_at
        assert execution.cancellation_requested_by == "runtime"


class RetryableValidationHandler(EchoHandler):
    def validate_input(self, input_document: object) -> None:
        raise RetryableTaskError("must not retry validation")


def test_retryable_signal_during_validation_is_non_retryable(database) -> None:
    agent_id = _enabled_agent(database)
    queued = _queued_task(database, agent_id, _registry())
    with database.session_scope() as session:
        result = AgentRuntime(session, _registry(RetryableValidationHandler())).run(queued.task_id)
    assert result.status == "failed"
    assert result.error_kind == "validation_failed"
    assert result.retry_at is None


class ValueErrorExecutionHandler(EchoHandler):
    def execute(self, input_document: object) -> object:
        raise ValueError("application failure is not implicitly transient")


def test_unknown_execution_value_error_fails_closed(database) -> None:
    agent_id = _enabled_agent(database)
    queued = _queued_task(database, agent_id, _registry())
    with database.session_scope() as session:
        result = AgentRuntime(session, _registry(ValueErrorExecutionHandler())).run(queued.task_id)
    assert result.status == "failed"
    assert result.error_kind == "unclassified"
    assert result.retry_at is None


def test_execution_final_outcomes_are_immutable_and_retained(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry()
    queued = _queued_task(database, agent_id, registry)
    with database.session_scope() as session:
        result = AgentRuntime(session, registry).run(queued.task_id)

    from agent.db.models import Execution

    with database.session_scope() as session:
        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        with pytest.raises(ValueError, match="final Execution records are immutable"):
            with session.begin_nested():
                execution.result_document = {"rewritten": True}
                session.flush()

    with database.session_scope() as session:
        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        with pytest.raises(ValueError, match="Execution history cannot be deleted"):
            with session.begin_nested():
                session.delete(execution)
                session.flush()


class LargeOutputHandler(EchoHandler):
    def execute(self, input_document: object) -> object:
        return {"payload": "x" * 300_000}


def test_runtime_persists_output_larger_than_legacy_limit(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry(LargeOutputHandler())
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        result = AgentRuntime(session, registry).run(queued.task_id)

    assert result.status == "succeeded"
    assert len(result.output_document["payload"]) == 300_000
    with database.session_scope() as session:
        from agent.db.models import Execution, Task

        execution = session.get(Execution, str(result.execution_id))
        task = session.get(Task, str(queued.task_id))
        assert execution is not None and task is not None
        assert execution.result_document == task.output_document


class OverLimitOutputHandler(EchoHandler):
    def execute(self, input_document: object) -> object:
        return {"payload": "x" * 1_048_577}


def test_runtime_rejects_output_above_one_mib_and_persists_failure(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry(OverLimitOutputHandler())
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        result = AgentRuntime(session, registry).run(queued.task_id)

    assert result.status == "failed"
    assert result.error_kind == "output_invalid"
    with database.session_scope() as session:
        from agent.db.models import Execution, Task

        execution = session.get(Execution, str(result.execution_id))
        task = session.get(Task, str(queued.task_id))
        assert execution is not None and task is not None
        assert execution.state == "failed"
        assert execution.result_document is None
        assert execution.error_document["error_kind"] == "output_invalid"
        assert task.status == "failed"
        assert task.output_document is None


class ProcessCrashHandler(EchoHandler):
    def __init__(self) -> None:
        self.crash_once = True

    def execute(self, input_document: object) -> object:
        if self.crash_once:
            self.crash_once = False
            raise SystemExit("simulated abrupt Worker process termination")
        return super().execute(input_document)


def test_worker_process_crash_rolls_back_claim_and_allows_safe_recovery(database) -> None:
    """An uncommitted in-flight Runtime attempt is rolled back when its process dies."""
    agent_id = _enabled_agent(database)
    handler = ProcessCrashHandler()
    registry = _registry(handler)
    queued = _queued_task(database, agent_id, registry)
    worker_id = uuid4()

    with pytest.raises(SystemExit, match="simulated abrupt Worker process termination"):
        with database.session_scope() as session:
            AgentRuntime(session, registry).run(queued.task_id, worker_id=worker_id)

    from agent.db.models import Execution, Task

    # The DB unit of work atomically rolls back Task claim, attempt increment, and
    # the in-progress Execution record; no stale running row or lost queue item remains.
    with database.session_scope() as session:
        task = session.get(Task, str(queued.task_id))
        assert task is not None
        assert task.status == "queued"
        assert task.queue_seq is not None
        assert task.attempts_used == 0
        assert (
            session.scalar(select(Execution).where(Execution.task_id == str(queued.task_id)))
            is None
        )

    # A restarted Runtime with a new Worker identity can safely claim the same Task.
    with database.session_scope() as session:
        recovered = AgentRuntime(session, registry).run(queued.task_id, worker_id=uuid4())
    assert recovered.status == "succeeded"
    assert recovered.attempts_used == 1

    with database.session_scope() as session:
        task = session.get(Task, str(queued.task_id))
        executions = list(
            session.scalars(
                select(Execution)
                .where(Execution.task_id == str(queued.task_id))
                .order_by(Execution.attempt_number)
            )
        )
        assert task is not None
        assert task.status == "succeeded"
        assert task.attempts_used == 1
        assert len(executions) == 1
        assert executions[0].state == "succeeded"
        assert executions[0].worker_id is not None
