from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from agent.db.session import Database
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


def _create_schedule(database: Database, *, start_at: str, every_seconds: int = 30):
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Minute Scheduler Agent")
        return ScheduleService(session).create_schedule(
            agent_id=agent.agent_id,
            name="Minute test",
            task_type="example.echo",
            task_type_version=1,
            input_document={"message": "test"},
            schedule_kind="interval",
            trigger_document={"every_seconds": every_seconds, "start_at": start_at},
        )


def test_minute_tick_emits_every_occurrence_in_last_completed_minute(database) -> None:
    schedule = _create_schedule(
        database, start_at="2026-01-01T12:00:00Z", every_seconds=30
    )
    emitted: list[DueOccurrence] = []
    scheduler = MinuteScheduler(database, emitted.append)

    result = scheduler.run_tick(datetime(2026, 1, 1, 12, 1, tzinfo=UTC))

    assert result.window_start == datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert result.window_end == datetime(2026, 1, 1, 12, 1, tzinfo=UTC)
    assert result.due_count == 2
    assert result.schedule_errors == 0
    assert [item.scheduled_for for item in emitted] == [
        datetime(2026, 1, 1, 12, 0, 30, tzinfo=UTC),
        datetime(2026, 1, 1, 12, 1, tzinfo=UTC),
    ]
    assert all(
        item.schedule.schedule_id == schedule.schedule_id for item in emitted
    )


def test_minute_tick_does_not_catch_up_older_missed_windows(database) -> None:
    _create_schedule(
        database, start_at="2026-01-01T12:00:00Z", every_seconds=60
    )
    emitted: list[DueOccurrence] = []
    scheduler = MinuteScheduler(database, emitted.append)

    result = scheduler.run_tick(datetime(2026, 1, 1, 12, 5, 20, tzinfo=UTC))

    assert result.window_start == datetime(2026, 1, 1, 12, 4, tzinfo=UTC)
    assert result.window_end == datetime(2026, 1, 1, 12, 5, tzinfo=UTC)
    assert [item.scheduled_for for item in emitted] == [
        datetime(2026, 1, 1, 12, 5, tzinfo=UTC)
    ]


def test_minute_scheduler_rejects_naive_clock_values(database) -> None:
    scheduler = MinuteScheduler(database, lambda _occurrence: None)
    with pytest.raises(ValueError, match="timezone-aware"):
        scheduler.run_tick(datetime(2026, 1, 1, 12, 1))
