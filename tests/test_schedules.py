from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

from agent.db.session import Database
from agent.registry import AgentRegistry
from agent.schedules import (
    ScheduleService,
    ScheduleValidationError,
    next_fire_time,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def database(tmp_path: Path):
    path = tmp_path / "schedules.db"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    db = Database(url)
    try:
        yield db, path
    finally:
        db.dispose()


def _agent_id(database: Database) -> str:
    with database.session_scope() as session:
        return str(AgentRegistry(session).register_agent("Schedule Agent").agent_id)


def test_schedule_definitions_persist_and_round_trip(database) -> None:
    db, path = database
    agent_id = _agent_id(db)
    with db.session_scope() as session:
        created = ScheduleService(session).create_schedule(
            agent_id=agent_id,
            name="Every five minutes",
            task_type="example.echo",
            task_type_version=1,
            input_document={"message": "hello"},
            schedule_kind="interval",
            trigger_document={
                "every_seconds": 300,
                "start_at": "2026-12-22T12:00:00-05:00",
            },
        )
    assert created.status == "active"
    assert created.timezone == "UTC"
    assert created.trigger_document == {
        "every_seconds": 300,
        "start_at": "2026-12-22T17:00:00+00:00",
    }
    db.dispose()

    reopened = Database(f"sqlite:///{path.as_posix()}")
    try:
        with reopened.session_scope() as session:
            stored = ScheduleService(session).get_schedule(created.schedule_id)
            assert stored.agent_id.hex == agent_id.replace("-", "")
            assert stored.input_document == {"message": "hello"}
            assert [item.schedule_id for item in ScheduleService(session).list_schedules()] == [
                created.schedule_id
            ]
    finally:
        reopened.dispose()


def test_interval_next_fire_is_anchored_and_strictly_after() -> None:
    start = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    assert (
        next_fire_time(
            "interval",
            {"every_seconds": 60, "start_at": start.isoformat()},
            "UTC",
            datetime(2026, 1, 1, 10, 2, 30, tzinfo=UTC),
        )
        == datetime(2026, 1, 1, 10, 3, tzinfo=UTC)
    )
    assert (
        next_fire_time(
            "interval",
            {"every_seconds": 60, "start_at": start.isoformat()},
            "UTC",
            start,
        )
        == datetime(2026, 1, 1, 10, 1, tzinfo=UTC)
    )


def test_cron_supports_lists_ranges_steps_and_weekdays() -> None:
    after = datetime(2026, 1, 5, 9, 1, tzinfo=UTC)  # Monday
    assert (
        next_fire_time(
            "cron",
            {"expression": "*/15 9-17 * * 1-5"},
            "UTC",
            after,
        )
        == datetime(2026, 1, 5, 9, 15, tzinfo=UTC)
    )


def test_cron_day_of_month_and_weekday_use_posix_or_semantics() -> None:
    after = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    # The 1st of the month is selected even when it is not Monday.
    assert (
        next_fire_time(
            "cron",
            {"expression": "0 12 1 * 1"},
            "UTC",
            after,
        )
        == datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    )


def test_cron_skips_nonexistent_local_time_during_dst_gap() -> None:
    after = datetime(2026, 3, 8, 5, 0, tzinfo=UTC)
    assert next_fire_time(
        "cron", {"expression": "30 2 * * *"}, "America/New_York", after
    ) == datetime(2026, 3, 9, 6, 30, tzinfo=UTC)


def test_cron_uses_only_first_occurrence_during_dst_fold() -> None:
    after = datetime(2026, 11, 1, 5, 45, tzinfo=UTC)
    assert next_fire_time(
        "cron", {"expression": "30 1 * * *"}, "America/New_York", after
    ) == datetime(2026, 11, 2, 6, 30, tzinfo=UTC)


def test_one_time_trigger_is_an_absolute_utc_instant() -> None:
    trigger = {"run_at": "2026-12-22T18:30:00+03:30"}
    assert (
        next_fire_time(
            "one_time",
            trigger,
            "UTC",
            datetime(2026, 12, 22, 14, 59, tzinfo=UTC),
        )
        == datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
    )
    assert next_fire_time(
        "one_time", trigger, "UTC", datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
    ) is None


@pytest.mark.parametrize(
    ("kind", "document", "timezone"),
    [
        ("interval", {"every_seconds": True, "start_at": "2026-01-01T00:00:00Z"}, "UTC"),
        ("interval", {"every_seconds": 0, "start_at": "2026-01-01T00:00:00Z"}, "UTC"),
        ("interval", {"every_seconds": 5, "start_at": "2026-01-01T00:00:00"}, "UTC"),
        ("cron", {"expression": "* * *"}, "UTC"),
        ("cron", {"expression": "61 * * * *"}, "UTC"),
        ("cron", {"expression": "0 0 * * *"}, "Not/AZone"),
        ("one_time", {"run_at": "2026-01-01T00:00:00"}, "UTC"),
        ("unknown", {}, "UTC"),
    ],
)
def test_invalid_trigger_definitions_are_rejected(kind, document, timezone) -> None:
    with pytest.raises(ScheduleValidationError):
        next_fire_time(
            kind,
            document,
            timezone,
            datetime(2025, 1, 1, tzinfo=UTC),
        )


def test_schedule_service_rejects_missing_agent(database) -> None:
    db, _ = database
    with pytest.raises(ScheduleValidationError, match="existing"):
        with db.session_scope() as session:
            ScheduleService(session).create_schedule(
                agent_id=uuid4(),
                task_type="example.echo",
                task_type_version=1,
                input_document={},
                schedule_kind="one_time",
                trigger_document={"run_at": "2026-12-22T15:00:00Z"},
            )


def test_schedule_input_must_be_json_and_within_dispatch_limit(database) -> None:
    db, _ = database
    agent_id = _agent_id(db)
    with pytest.raises(ScheduleValidationError):
        with db.session_scope() as session:
            ScheduleService(session).create_schedule(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"invalid": float("nan")},
                schedule_kind="one_time",
                trigger_document={"run_at": "2026-12-22T15:00:00Z"},
            )
    with pytest.raises(ScheduleValidationError):
        with db.session_scope() as session:
            ScheduleService(session).create_schedule(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"large": "x" * (256 * 1024)},
                schedule_kind="one_time",
                trigger_document={"run_at": "2026-12-22T15:00:00Z"},
            )
