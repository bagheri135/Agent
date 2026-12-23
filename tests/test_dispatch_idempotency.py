from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from agent.db.session import Database
from agent.dispatch import (
    DispatchLayer,
    IdempotencyConflictError,
    TaskSubmission,
    schedule_occurrence_key,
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
    path = tmp_path / "idempotency.db"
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
        agent = AgentRegistry(session).register_agent("Idempotency Test Agent")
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
        "idempotency_key": "manual-request-001",
    }
    values.update(overrides)
    return TaskSubmission(**values)


def test_repeated_key_returns_original_task_without_extra_queue_entry(database) -> None:
    agent_id = _enabled_agent(database)
    with database.session_scope() as session:
        first = DispatchLayer(session, AcceptTaskTypes()).enqueue(_submission(agent_id))
    with database.session_scope() as session:
        dispatch = DispatchLayer(session, AcceptTaskTypes())
        repeated = dispatch.enqueue(_submission(agent_id))
        queued = dispatch.list_queued()
    assert repeated.task_id == first.task_id
    assert repeated.queue_seq == first.queue_seq == 1
    assert len(queued) == 1


def test_reusing_key_for_different_payload_is_rejected(database) -> None:
    agent_id = _enabled_agent(database)
    with database.session_scope() as session:
        dispatch = DispatchLayer(session, AcceptTaskTypes())
        dispatch.enqueue(_submission(agent_id))
        with pytest.raises(IdempotencyConflictError):
            dispatch.enqueue(_submission(agent_id, input_document={"message": "different"}))
        assert len(dispatch.list_queued()) == 1


def test_schedule_occurrence_gets_stable_automatic_key(database) -> None:
    agent_id = _enabled_agent(database)
    schedule_id = "a8a6a5d7-77a4-4c19-8f10-4e5a5a4e0123"
    occurrence = datetime(2026, 12, 22, 21, 30, tzinfo=UTC)
    submission = _submission(
        agent_id,
        source_kind="schedule",
        schedule_id=schedule_id,
        scheduled_for=occurrence,
        idempotency_key=None,
    )
    with database.session_scope() as session:
        dispatch = DispatchLayer(session, AcceptTaskTypes())
        first = dispatch.enqueue(submission)
        second = dispatch.enqueue(submission)
    assert first.task_id == second.task_id
    assert first.idempotency_key == schedule_occurrence_key(schedule_id, occurrence)


def test_occurrence_key_normalizes_equivalent_timezone_instants() -> None:
    schedule_id = "a8a6a5d7-77a4-4c19-8f10-4e5a5a4e0123"
    utc_instant = datetime(2026, 12, 22, 21, 30, tzinfo=UTC)
    equivalent = datetime(2026, 12, 22, 17, 30, tzinfo=timezone(timedelta(hours=-4)))
    assert schedule_occurrence_key(schedule_id, utc_instant) == schedule_occurrence_key(
        schedule_id, equivalent
    )


def test_distinct_keys_admit_distinct_tasks(database) -> None:
    agent_id = _enabled_agent(database)
    with database.session_scope() as session:
        dispatch = DispatchLayer(session, AcceptTaskTypes())
        first = dispatch.enqueue(_submission(agent_id, idempotency_key="request-1"))
        second = dispatch.enqueue(_submission(agent_id, idempotency_key="request-2"))
        assert first.task_id != second.task_id
        assert [item.queue_seq for item in dispatch.list_queued()] == [1, 2]
