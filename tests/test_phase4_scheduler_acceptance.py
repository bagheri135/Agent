from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event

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


class AcceptTaskTypes:
    def validate_input(self, task_type: str, version: int, input_document: object) -> None:
        if task_type != "example.echo" or version != 1:
            raise ValueError("unsupported task type")


@pytest.fixture
def database(tmp_path: Path):
    path = tmp_path / "phase4-scheduler-acceptance.db"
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
        agent = AgentRegistry(session).register_agent("Phase 4 Acceptance Agent")
        agent_id = str(agent.agent_id)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(agent_id)
    return agent_id


def _create_interval_schedules(
    database: Database, *, count: int, every_seconds: int, start_at: datetime
) -> tuple[str, list[str]]:
    agent_id = _enabled_agent(database)
    schedule_ids = []
    with database.session_scope() as session:
        service = ScheduleService(session)
        for index in range(count):
            schedule = service.create_schedule(
                agent_id=agent_id,
                name=f"Acceptance schedule {index}",
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": "phase4"},
                schedule_kind="interval",
                trigger_document={
                    "every_seconds": every_seconds,
                    "start_at": start_at.isoformat(),
                },
            )
            schedule_ids.append(str(schedule.schedule_id))
    return agent_id, schedule_ids


def _start_at() -> datetime:
    return (
        datetime.now(UTC).replace(second=0, microsecond=0)
        + timedelta(minutes=1, seconds=1)
    )


def _dispatch_callback(database: Database, agent_id: str):
    def dispatch(item: DueOccurrence) -> None:
        with database.session_scope() as session:
            DispatchLayer(session, AcceptTaskTypes()).enqueue(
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

    return dispatch


def test_run_forever_uses_minute_boundary_and_recovers_after_late_wakeup(
    monkeypatch,
) -> None:
    initial = datetime(2026, 12, 23, 12, 0, 30, tzinfo=UTC)
    late_wakeup = datetime(2026, 12, 23, 12, 3, 12, tzinfo=UTC)
    current = [initial]
    delays: list[float] = []
    ticks: list[datetime] = []
    stop = Event()
    scheduler = MinuteScheduler.__new__(MinuteScheduler)
    scheduler._clock = lambda: current[0]
    scheduler._wait = lambda seconds: (
        delays.append(seconds),
        current.__setitem__(0, late_wakeup),
    )

    def run_tick(now: datetime) -> None:
        ticks.append(now)
        stop.set()

    monkeypatch.setattr(
        MinuteScheduler, "run_tick", lambda self, now=None: run_tick(now)
    )
    scheduler.run_forever(stop)

    assert delays == [30.0]
    assert ticks == [late_wakeup]


def test_pressure_is_bounded_per_schedule_and_preserves_all_backlog(database) -> None:
    db, _ = database
    start_at = _start_at()
    _, schedule_ids = _create_interval_schedules(db, count=3, every_seconds=1, start_at=start_at)
    cutoff = start_at.replace(second=0, microsecond=0) + timedelta(minutes=5)
    emitted: list[DueOccurrence] = []

    first = MinuteScheduler(db, emitted.append).run_tick(cutoff)
    assert first.due_count == 180
    assert first.schedule_errors == 0
    assert first.schedules_with_backlog == 3
    assert {str(item.schedule.schedule_id) for item in emitted} == set(schedule_ids)
    assert all(
        sum(str(item.schedule.schedule_id) == schedule_id for item in emitted) == 60
        for schedule_id in schedule_ids
    )

    second = MinuteScheduler(db, emitted.append).run_tick(cutoff)
    assert second.due_count == 180
    assert second.schedule_errors == 0
    assert second.schedules_with_backlog == 3
    assert len(emitted) == 360
    for schedule_id in schedule_ids:
        matching = (
            item for item in emitted if str(item.schedule.schedule_id) == schedule_id
        )
        occurrences = [item.scheduled_for for item in matching]
        assert len(occurrences) == 120
        assert occurrences == sorted(set(occurrences))


def test_dispatch_recovery_survives_database_reopen_without_duplicate_tasks(
    database,
) -> None:
    db, path = database
    start_at = _start_at()
    agent_id, schedule_ids = _create_interval_schedules(
        db, count=1, every_seconds=10, start_at=start_at
    )
    cutoff = start_at.replace(second=0, microsecond=0) + timedelta(minutes=15)

    first = MinuteScheduler(db, _dispatch_callback(db, agent_id)).run_tick(cutoff)
    assert first.due_count == 60
    assert first.schedules_with_backlog == 1
    with db.session_scope() as session:
        assert session.scalar(select(func.count()).select_from(Task)) == 60
    db.dispose()

    reopened = Database(f"sqlite:///{path.as_posix()}")
    try:
        second = MinuteScheduler(
            reopened, _dispatch_callback(reopened, agent_id)
        ).run_tick(cutoff)
        assert second.due_count == 30
        assert second.schedule_errors == 0
        assert second.schedules_with_backlog == 0
        with reopened.session_scope() as session:
            tasks = session.scalars(
                select(Task)
                .where(Task.schedule_id == schedule_ids[0])
                .order_by(Task.queue_seq)
            ).all()
            assert len(tasks) == 90
            assert len({task.idempotency_key for task in tasks}) == 90
            assert [task.queue_seq for task in tasks] == list(range(1, 91))
    finally:
        reopened.dispose()
