from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select

from agent.db.models import Task
from agent.db.session import Database
from agent.dispatch import DispatchLayer, TaskSubmission
from agent.lifecycle import AgentLifecycleService
from agent.minute_scheduler import DueOccurrence, MinuteScheduler
from agent.registry import AgentRegistry
from agent.schedules import ScheduleService

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def database(tmp_path: Path):
    path = tmp_path / "minute-scheduler.db"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    db = Database(url)
    try:
        yield db
    finally:
        db.dispose()


def _create_schedule(database: Database, *, every_seconds: int = 30):
    start_at = datetime.now(UTC).replace(second=0, microsecond=0) + timedelta(minutes=1, seconds=1)
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Minute Scheduler Agent")
        schedule = ScheduleService(session).create_schedule(
            agent_id=agent.agent_id,
            name="Recovery test",
            task_type="example.echo",
            task_type_version=1,
            input_document={"message": "test"},
            schedule_kind="interval",
            trigger_document={
                "every_seconds": every_seconds,
                "start_at": start_at.isoformat(),
            },
        )
        return schedule, start_at


def _cutoff(start_at: datetime, minutes: int = 4) -> datetime:
    return start_at.replace(second=0, microsecond=0) + timedelta(minutes=minutes)


def test_restart_recovers_missed_occurrences_and_persists_cursor(database) -> None:
    _, start_at = _create_schedule(database, every_seconds=1)
    cutoff = _cutoff(start_at)
    first_process_events: list[DueOccurrence] = []

    first_result = MinuteScheduler(database, first_process_events.append).run_tick(cutoff)

    assert first_result.due_count == 60
    assert first_result.schedules_with_backlog == 1
    assert first_process_events[0].scheduled_for == start_at
    assert first_process_events[-1].scheduled_for == start_at + timedelta(seconds=59)

    restarted_events: list[DueOccurrence] = []
    second_result = MinuteScheduler(database, restarted_events.append).run_tick(cutoff)

    assert second_result.due_count == 60
    assert second_result.schedule_errors == 0
    assert restarted_events[0].scheduled_for == start_at + timedelta(seconds=60)


def test_failed_dispatch_does_not_advance_cursor_and_retries_same_occurrence(database) -> None:
    _, start_at = _create_schedule(database)
    cutoff = _cutoff(start_at, minutes=2)
    seen: list[datetime] = []

    def failing_callback(item: DueOccurrence) -> None:
        seen.append(item.scheduled_for)
        if len(seen) == 2:
            raise RuntimeError("simulated dispatch failure")

    first = MinuteScheduler(database, failing_callback).run_tick(cutoff)
    assert first.due_count == 1
    assert first.schedule_errors == 1
    assert first.schedules_with_backlog == 1

    recovered: list[DueOccurrence] = []
    second = MinuteScheduler(database, recovered.append).run_tick(cutoff)
    assert second.due_count == 3
    assert [item.scheduled_for for item in recovered] == [
        seen[1],
        seen[1] + timedelta(seconds=30),
        seen[1] + timedelta(seconds=60),
    ]


def test_recovery_is_bounded_and_retains_remaining_backlog(database) -> None:
    _, start_at = _create_schedule(database, every_seconds=1)
    cutoff = _cutoff(start_at, minutes=5)
    emitted: list[DueOccurrence] = []

    first = MinuteScheduler(database, emitted.append).run_tick(cutoff)
    assert first.due_count == 60
    assert first.schedules_with_backlog == 1

    second = MinuteScheduler(database, emitted.append).run_tick(cutoff)
    assert second.due_count == 60
    assert second.schedules_with_backlog == 1
    assert len(emitted) == 120


def test_dispatch_commit_before_cursor_crash_is_idempotent(database) -> None:
    start_at = datetime.now(UTC).replace(second=0, microsecond=0) + timedelta(minutes=1, seconds=1)
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Recovery Dispatch Agent")
        agent_id = str(agent.agent_id)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(agent_id)
    with database.session_scope() as session:
        ScheduleService(session).create_schedule(
            agent_id=agent_id,
            name="Crash boundary",
            task_type="example.echo",
            task_type_version=1,
            input_document={"message": "recovery"},
            schedule_kind="interval",
            trigger_document={"every_seconds": 30, "start_at": start_at.isoformat()},
        )

    submitted_ids: list[str] = []

    class AcceptTaskTypes:
        def validate_input(self, task_type: str, version: int, input_document: object) -> None:
            assert (task_type, version) == ("example.echo", 1)

    def dispatch_then_crash_once(item: DueOccurrence) -> None:
        with database.session_scope() as session:
            task = DispatchLayer(session, AcceptTaskTypes()).enqueue(
                TaskSubmission(
                    agent_id=agent_id,
                    task_type=item.schedule.task_type,
                    task_type_version=item.schedule.task_type_version,
                    input_document=item.schedule.input_document,
                    source_kind="schedule",
                    schedule_id=str(item.schedule.schedule_id),
                    scheduled_for=item.scheduled_for,
                )
            )
            submitted_ids.append(str(task.task_id))
        if len(submitted_ids) == 1:
            raise RuntimeError("simulated crash after Dispatch commit")

    cutoff = _cutoff(start_at, minutes=2)
    first = MinuteScheduler(database, dispatch_then_crash_once).run_tick(cutoff)
    assert first.due_count == 0
    assert first.schedule_errors == 1

    second = MinuteScheduler(database, dispatch_then_crash_once).run_tick(cutoff)
    assert second.due_count == 4
    assert len(submitted_ids) == 5
    assert submitted_ids[0] == submitted_ids[1]
    assert len(set(submitted_ids)) == 4
    with database.session_scope() as session:
        assert session.scalar(select(func.count()).select_from(Task)) == 4


def test_recovery_rejects_naive_cutoff(database) -> None:
    scheduler = MinuteScheduler(database, lambda _occurrence: None)
    with pytest.raises(ValueError, match="timezone-aware"):
        scheduler.run_tick(datetime(2026, 12, 23, 0, 1))
