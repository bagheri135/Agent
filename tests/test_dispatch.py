from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

from agent.db.session import Database
from agent.dispatch import (
    DispatchAgentUnavailableError,
    DispatchLayer,
    DispatchValidationError,
    TaskSubmission,
)
from agent.lifecycle import AgentLifecycleService
from agent.registry import AgentRegistry

ROOT = Path(__file__).resolve().parents[1]


class AcceptTaskTypes:
    def validate_input(self, task_type: str, version: int, input_document: object) -> None:
        if task_type != "example.echo" or version != 1:
            raise ValueError("unknown task type")
        if not isinstance(input_document, dict) or "message" not in input_document:
            raise ValueError("invalid input")


@pytest.fixture
def database(tmp_path: Path):
    path = tmp_path / "dispatch.db"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    db = Database(url)
    try:
        yield db, path
    finally:
        db.dispose()


def _enabled_agent(database: Database) -> str:
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Dispatch Test Agent")
        identifier = str(agent.agent_id)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(identifier)
    return identifier


def _submission(agent_id: str, **overrides) -> TaskSubmission:
    values = {
        "agent_id": agent_id,
        "task_type": "example.echo",
        "task_type_version": 1,
        "input_document": {"message": "hello"},
    }
    values.update(overrides)
    return TaskSubmission(**values)


def test_enqueue_persists_task_across_database_reopen(database) -> None:
    db, path = database
    agent_id = _enabled_agent(db)
    with db.session_scope() as session:
        task = DispatchLayer(session, AcceptTaskTypes()).enqueue(_submission(agent_id))
    assert task.status == "queued"
    assert task.queue_seq == 1
    assert task.priority == 3
    assert task.retry_policy == {
        "max_attempts": 3,
        "retry_base_delay_seconds": 30,
        "retry_max_delay_seconds": 600,
    }
    db.dispose()

    reopened = Database(f"sqlite:///{path.as_posix()}")
    try:
        with reopened.session_scope() as session:
            queued = DispatchLayer(session, AcceptTaskTypes()).get_task(task.task_id)
            assert queued.task_id == task.task_id
            assert queued.status == "queued"
            assert queued.input_document == {"message": "hello"}
            assert queued.queue_seq == 1
    finally:
        reopened.dispose()


def test_queue_orders_by_priority_then_fifo(database) -> None:
    db, _ = database
    agent_id = _enabled_agent(db)
    with db.session_scope() as session:
        dispatch = DispatchLayer(session, AcceptTaskTypes())
        low_first = dispatch.enqueue(_submission(agent_id, priority=2))
        high = dispatch.enqueue(_submission(agent_id, priority=5))
        low_second = dispatch.enqueue(_submission(agent_id, priority=2))
        assert [item.task_id for item in dispatch.list_queued()] == [
            high.task_id,
            low_first.task_id,
            low_second.task_id,
        ]
        assert [item.queue_seq for item in (low_first, high, low_second)] == [1, 2, 3]


def test_agent_defaults_are_snapshotted_when_task_is_queued(database) -> None:
    db, _ = database
    with db.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Defaults Agent")
        agent_id = str(agent.agent_id)
    with db.session_scope() as session:
        from agent.configuration import AgentConfigurationService

        AgentConfigurationService(session).update_configuration(
            agent_id,
            expected_revision=1,
            document={
                "task_defaults": {
                    "priority": 4,
                    "max_attempts": 5,
                    "timeout_seconds": 120,
                }
            },
        )
    with db.session_scope() as session:
        AgentLifecycleService(session).enable_agent(agent_id)
    with db.session_scope() as session:
        task = DispatchLayer(session, AcceptTaskTypes()).enqueue(_submission(agent_id))
    assert task.priority == 4
    assert task.retry_policy["max_attempts"] == 5
    assert task.timeout_seconds == 120


def test_disabled_agent_cannot_enqueue(database) -> None:
    db, _ = database
    with db.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Disabled Agent")
    with pytest.raises(DispatchAgentUnavailableError):
        with db.session_scope() as session:
            DispatchLayer(session, AcceptTaskTypes()).enqueue(_submission(str(agent.agent_id)))


@pytest.mark.parametrize(
    "overrides",
    [
        {"priority": 0},
        {"max_attempts": 11},
        {"retry_base_delay_seconds": 601},
        {"retry_base_delay_seconds": 60, "retry_max_delay_seconds": 30},
        {"timeout_seconds": 0},
        {"task_type_version": True},
        {"input_document": {"bad": float("nan")}},
        {"input_document": {"bad": object()}},
        {"input_document": {"bad": "x" * (256 * 1024)}},
        {"source_kind": "manual", "schedule_id": str(uuid4())},
        {"source_kind": "schedule", "schedule_id": str(uuid4())},
        {
            "source_kind": "schedule",
            "schedule_id": str(uuid4()),
            "scheduled_for": datetime(2026, 1, 1),
        },
    ],
)
def test_invalid_submission_is_rejected_without_queue_row(database, overrides) -> None:
    db, _ = database
    agent_id = _enabled_agent(db)
    with pytest.raises(DispatchValidationError):
        with db.session_scope() as session:
            DispatchLayer(session, AcceptTaskTypes()).enqueue(_submission(agent_id, **overrides))
    with db.session_scope() as session:
        assert DispatchLayer(session, AcceptTaskTypes()).list_queued() == []


def test_unknown_task_type_fails_closed(database) -> None:
    db, _ = database
    agent_id = _enabled_agent(db)
    with pytest.raises(DispatchValidationError, match="validation failed"):
        with db.session_scope() as session:
            DispatchLayer(session, AcceptTaskTypes()).enqueue(
                _submission(agent_id, task_type="unknown.task")
            )


def test_enqueue_and_queue_sequence_roll_back_as_one_transaction(database) -> None:
    db, _ = database
    agent_id = _enabled_agent(db)
    with pytest.raises(RuntimeError):
        with db.session_scope() as session:
            DispatchLayer(session, AcceptTaskTypes()).enqueue(_submission(agent_id))
            raise RuntimeError("rollback")
    with db.session_scope() as session:
        task = DispatchLayer(session, AcceptTaskTypes()).enqueue(_submission(agent_id))
    assert task.queue_seq == 1
