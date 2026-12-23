from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from agent.concurrency import ConcurrencyValidationError, ScheduleConcurrencyService
from agent.db.session import Database
from agent.dispatch import DispatchLayer, TaskSubmission
from agent.lifecycle import AgentLifecycleService
from agent.registry import AgentRegistry
from agent.schedules import ScheduleService

ROOT = Path(__file__).resolve().parents[1]


class AcceptTaskTypes:
    def validate_input(self, task_type: str, version: int, input_document: object) -> None:
        if task_type != "example.echo" or version != 1:
            raise ValueError("unknown task type")


@pytest.fixture
def database(tmp_path: Path):
    path = tmp_path / "schedule-concurrency.db"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    db = Database(url)
    try:
        yield db
    finally:
        db.dispose()


def _schedule_and_tasks(database: Database) -> tuple[str, str, str]:
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Concurrency Agent")
        agent_id = str(agent.agent_id)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(agent_id)
    with database.session_scope() as session:
        schedule = ScheduleService(session).create_schedule(
            agent_id=agent_id,
            name="Serialized schedule",
            task_type="example.echo",
            task_type_version=1,
            input_document={"message": "scheduled"},
            schedule_kind="interval",
            trigger_document={"every_seconds": 60, "start_at": "2026-12-22T12:00:00Z"},
        )
        schedule_id = str(schedule.schedule_id)
    with database.session_scope() as session:
        dispatch = DispatchLayer(session, AcceptTaskTypes())
        first = dispatch.enqueue(
            TaskSubmission(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": "one"},
                source_kind="schedule",
                schedule_id=schedule_id,
                scheduled_for=datetime(2026, 12, 22, 12, 1, tzinfo=UTC),
            )
        )
        second = dispatch.enqueue(
            TaskSubmission(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": "two"},
                source_kind="schedule",
                schedule_id=schedule_id,
                scheduled_for=datetime(2026, 12, 22, 12, 2, tzinfo=UTC),
            )
        )
    return schedule_id, str(first.task_id), str(second.task_id)


def test_only_one_unexpired_task_lease_is_allowed_per_schedule(database: Database) -> None:
    schedule_id, first_task, second_task = _schedule_and_tasks(database)
    with database.session_scope() as session:
        service = ScheduleConcurrencyService(session)
        first = service.acquire(schedule_id, first_task)
        assert first is not None
        assert first.fencing_token == 1
        assert str(first.task_id) == first_task
        assert service.acquire(schedule_id, second_task) is None


def test_expired_lease_takeover_increments_fencing_token_and_rejects_stale_owner(
    database: Database,
) -> None:
    schedule_id, first_task, second_task = _schedule_and_tasks(database)
    clock = [datetime(2026, 12, 22, 12, 0, tzinfo=UTC)]
    with database.session_scope() as session:
        first = ScheduleConcurrencyService(session, clock=lambda: clock[0]).acquire(
            schedule_id, first_task, lease_seconds=30
        )
        assert first is not None
    clock[0] += timedelta(seconds=30)
    with database.session_scope() as session:
        service = ScheduleConcurrencyService(session, clock=lambda: clock[0])
        second = service.acquire(schedule_id, second_task, lease_seconds=30)
        assert second is not None
        assert second.fencing_token == first.fencing_token + 1
        assert not service.release(first)
        assert service.renew(first) is None
        assert service.release(second)


def test_renewal_extends_only_current_live_lease_and_release_unlocks_schedule(
    database: Database,
) -> None:
    schedule_id, first_task, second_task = _schedule_and_tasks(database)
    clock = [datetime(2026, 12, 22, 12, 0, tzinfo=UTC)]
    with database.session_scope() as session:
        service = ScheduleConcurrencyService(session, clock=lambda: clock[0])
        first = service.acquire(schedule_id, first_task, lease_seconds=30)
        assert first is not None
        renewed = service.renew(first, lease_seconds=90)
        assert renewed is not None
        assert renewed.expires_at == clock[0] + timedelta(seconds=90)
        assert service.acquire(schedule_id, second_task) is None
        assert service.release(renewed)
        second = service.acquire(schedule_id, second_task)
        assert second is not None
        assert second.fencing_token == renewed.fencing_token + 1


def test_expired_lease_cannot_be_renewed_or_released_by_old_owner(database: Database) -> None:
    schedule_id, first_task, _ = _schedule_and_tasks(database)
    clock = [datetime(2026, 12, 22, 12, 0, tzinfo=UTC)]
    with database.session_scope() as session:
        lease = ScheduleConcurrencyService(session, clock=lambda: clock[0]).acquire(
            schedule_id, first_task, lease_seconds=5
        )
        assert lease is not None
    clock[0] += timedelta(seconds=6)
    with database.session_scope() as session:
        service = ScheduleConcurrencyService(session, clock=lambda: clock[0])
        assert service.renew(lease) is None
        assert not service.release(lease)


@pytest.mark.parametrize("duration", [0, -1, 86_401, True, 1.5, "30"])
def test_invalid_lease_duration_is_rejected(database: Database, duration: object) -> None:
    schedule_id, first_task, _ = _schedule_and_tasks(database)
    with database.session_scope() as session:
        with pytest.raises(ConcurrencyValidationError, match="lease_seconds"):
            ScheduleConcurrencyService(session).acquire(
                schedule_id, first_task, lease_seconds=duration
            )


def test_task_from_another_schedule_cannot_acquire_the_schedule_lease(database: Database) -> None:
    schedule_id, _, _ = _schedule_and_tasks(database)
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Other Agent")
        agent_id = str(agent.agent_id)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(agent_id)
    with database.session_scope() as session:
        other_schedule = ScheduleService(session).create_schedule(
            agent_id=agent_id,
            name="Other schedule",
            task_type="example.echo",
            task_type_version=1,
            input_document={"message": "other"},
            schedule_kind="interval",
            trigger_document={"every_seconds": 60, "start_at": "2026-12-22T12:00:00Z"},
        )
    with database.session_scope() as session:
        other_task = DispatchLayer(session, AcceptTaskTypes()).enqueue(
            TaskSubmission(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": "other"},
                source_kind="schedule",
                schedule_id=other_schedule.schedule_id,
                scheduled_for=datetime(2026, 12, 22, 12, 1, tzinfo=UTC),
            )
        )
    with database.session_scope() as session:
        with pytest.raises(ConcurrencyValidationError, match="belonging to schedule_id"):
            ScheduleConcurrencyService(session).acquire(schedule_id, other_task.task_id)
