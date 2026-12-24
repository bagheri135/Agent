from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from agent.db.models import Execution, Task
from agent.db.session import Database
from agent.dispatch import DispatchLayer, TaskSubmission
from agent.lifecycle import AgentLifecycleService
from agent.registry import AgentRegistry
from agent.runtime import AgentRuntime, RetryableTaskError, TaskHandlerRegistry, TaskNotReadyError
from agent.worker import WorkerManager

ROOT = Path(__file__).resolve().parents[1]


class RetryOnceHandler:
    """Fail transiently once, then return a successful JSON result."""

    def __init__(self) -> None:
        self.calls = 0

    def validate_input(self, input_document: object) -> None:
        if not isinstance(input_document, dict) or not isinstance(
            input_document.get("message"), str
        ):
            raise ValueError("message is required")

    def execute(self, input_document: object) -> object:
        assert isinstance(input_document, dict)
        self.calls += 1
        if self.calls == 1:
            raise RetryableTaskError("temporary downstream failure")
        return {"echo": input_document["message"]}


@pytest.fixture
def database(tmp_path: Path):
    database_path = tmp_path / "phase5_acceptance.db"
    url = f"sqlite:///{database_path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    db = Database(url)
    try:
        yield db
    finally:
        db.dispose()


def test_phase5_worker_retry_then_success_persists_complete_attempt_history(database) -> None:
    """Exercise Dispatch -> Worker -> Runtime -> retry -> persisted success end to end."""
    now = [datetime(2026, 12, 24, tzinfo=UTC)]
    handler = RetryOnceHandler()
    registry = TaskHandlerRegistry()
    registry.register("phase5.retry-once", 1, handler)

    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Phase 5 Acceptance Agent")
        agent_id = str(agent.agent_id)

    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(agent_id)

    with database.session_scope() as session:
        queued = DispatchLayer(session, registry, clock=lambda: now[0]).enqueue(
            TaskSubmission(
                agent_id=agent_id,
                task_type="phase5.retry-once",
                task_type_version=1,
                input_document={"message": "end-to-end"},
                max_attempts=2,
                retry_base_delay_seconds=3,
                retry_max_delay_seconds=3,
            )
        )

    with database.session_scope() as session:
        runtime = AgentRuntime(session, registry, clock=lambda: now[0])
        manager = WorkerManager(runtime=runtime)
        first_worker = manager.register_worker(capacity=1)
        manager.start_worker(first_worker.worker_id)
        manager.complete_registration(first_worker.worker_id)

        first = manager.assign(queued.task_id)

    retry_at = now[0] + timedelta(seconds=3)
    assert first.runtime_result.status == "retry_scheduled"
    assert first.runtime_result.error_kind == "temporary_unavailable"
    assert first.runtime_result.retry_at == retry_at
    assert first_worker.occupied == 0
    assert first_worker.occupied_task_ids == set()

    with database.session_scope() as session:
        dispatch = DispatchLayer(session, registry, clock=lambda: now[0])
        assert dispatch.list_queued() == []
        with pytest.raises(TaskNotReadyError):
            AgentRuntime(session, registry, clock=lambda: now[0]).run(queued.task_id)

    now[0] = retry_at
    with database.session_scope() as session:
        dispatch = DispatchLayer(session, registry, clock=lambda: now[0])
        due_tasks = dispatch.list_queued()
        assert [task.task_id for task in due_tasks] == [queued.task_id]

        runtime = AgentRuntime(session, registry, clock=lambda: now[0])
        manager = WorkerManager(runtime=runtime)
        second_worker = manager.register_worker(capacity=1)
        manager.start_worker(second_worker.worker_id)
        manager.complete_registration(second_worker.worker_id)

        second = manager.assign(queued.task_id)

    assert second.runtime_result.status == "succeeded"
    assert second.runtime_result.output_document == {"echo": "end-to-end"}
    assert second.runtime_result.attempts_used == 2
    assert second_worker.occupied == 0
    assert second_worker.occupied_task_ids == set()
    assert handler.calls == 2

    with database.session_scope() as session:
        task = session.get(Task, str(queued.task_id))
        assert task is not None
        assert task.status == "succeeded"
        assert task.input_document == {"message": "end-to-end"}
        assert task.output_document == {"echo": "end-to-end"}
        assert task.attempts_used == 2
        assert task.queue_seq is None
        assert task.next_attempt_at is None

        executions = list(
            session.scalars(
                select(Execution)
                .where(Execution.task_id == str(queued.task_id))
                .order_by(Execution.attempt_number)
            )
        )

    assert [execution.attempt_number for execution in executions] == [1, 2]
    assert [execution.state for execution in executions] == ["failed", "succeeded"]
    assert executions[0].error_document["error_kind"] == "temporary_unavailable"
    assert executions[0].result_document is None
    assert executions[1].error_document is None
    assert executions[1].result_document == {"echo": "end-to-end"}
    assert all(execution.finished_at is not None for execution in executions)
    assert all(execution.duration_ms >= 0 for execution in executions)
