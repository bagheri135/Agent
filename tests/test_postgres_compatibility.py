"""PostgreSQL compatibility acceptance test for the Phase 3 persistence layer."""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.engine import make_url

from agent.configuration import AgentConfigurationService
from agent.db.session import Database
from agent.lifecycle import AgentLifecycleService
from agent.registry import AgentNameConflictError, AgentRegistry
from agent.schedules import ScheduleService

ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_HEAD = "0007_schedule_recovery_cursors"


def test_postgresql_migrations_registry_and_lifecycle_round_trip() -> None:
    """Exercise migrations and Registry against a disposable PostgreSQL DB."""
    database_url = os.getenv("AGENT_TEST_POSTGRES_URL")
    if not database_url:
        pytest.skip(
            "set AGENT_TEST_POSTGRES_URL to run the PostgreSQL compatibility test"
        )
    pytest.importorskip("psycopg")
    url = make_url(database_url)
    assert url.drivername == "postgresql+psycopg"
    assert url.database == "agent_test", (
        "refusing destructive test outside dedicated agent_test DB"
    )

    engine = create_engine(database_url, pool_pre_ping=True)
    database = Database(database_url)
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    try:
        assert inspect(engine).get_table_names(schema="public") == []
        command.upgrade(config, "head")
        inspector = inspect(engine)
        assert set(inspector.get_table_names(schema="public")) == {
            "alembic_version",
            "agents",
            "agent_configs",
            "queue_counters",
            "tasks",
            "schedules",
            "schedule_concurrency_locks",
            "schedule_recovery_cursors",
        }
        fks = {item["name"]: item for item in inspector.get_foreign_keys("agents")}
        assert fks["fk_agents_config"]["options"] == {
            "deferrable": True,
            "initially": "DEFERRED",
        }
        with engine.connect() as connection:
            indexdef = connection.exec_driver_sql(
                "SELECT indexdef FROM pg_indexes "
                "WHERE schemaname='public' AND indexname='uq_agents_active_name_key'"
            ).scalar_one()
        assert "WHERE" in indexdef.upper() and "status" in indexdef.lower()

        with database.session_scope() as session:
            registry = AgentRegistry(session)
            first = registry.register_agent("PostgreSQL Agent", "compatibility test")
            second = registry.register_agent("Independent PostgreSQL Agent")
            assert first.created_at.tzinfo is not None
            assert first.configuration.revision == 1
            assert len(registry.list_agents()) == 2

        with pytest.raises(AgentNameConflictError):
            with database.session_scope() as session:
                AgentRegistry(session).register_agent(" postgresql agent ")

        with database.session_scope() as session:
            changed = AgentConfigurationService(session).update_configuration(
                first.agent_id,
                expected_revision=1,
                document={"task_defaults": {"priority": 4}},
            )
            assert changed.revision == 2
            assert changed.document["task_defaults"] == {"priority": 4}

        with database.session_scope() as session:
            assert (
                AgentLifecycleService(session).enable_agent(first.agent_id).status
                == "enabled"
            )
        with database.session_scope() as session:
            from agent.dispatch import DispatchLayer, TaskSubmission

            class _Accept:
                def validate_input(
                    self, task_type: str, version: int, input_document: object
                ) -> None:
                    if task_type != "example.echo" or version != 1:
                        raise ValueError("unsupported")

            queued = DispatchLayer(session, _Accept()).enqueue(
                TaskSubmission(
                    agent_id=first.agent_id,
                    task_type="example.echo",
                    task_type_version=1,
                    input_document={"message": "postgres"},
                )
            )
            assert queued.status == "queued"
            assert queued.queue_seq == 1

        with database.session_scope() as session:
            from agent.dispatch import DispatchLayer

            class _Accept:
                def validate_input(
                    self, task_type: str, version: int, input_document: object
                ) -> None:
                    return None

            persisted = DispatchLayer(session, _Accept()).get_task(queued.task_id)
            assert persisted.input_document == {"message": "postgres"}
            assert persisted.created_at.tzinfo is not None

        with database.session_scope() as session:
            schedule = ScheduleService(session).create_schedule(
                agent_id=first.agent_id,
                name="PostgreSQL cron",
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": "postgres schedule"},
                schedule_kind="cron",
                trigger_document={"expression": "*/10 * * * *"},
                timezone="UTC",
            )
            assert schedule.status == "active"
        with database.session_scope() as session:
            stored_schedule = ScheduleService(session).get_schedule(
                schedule.schedule_id
            )
            assert stored_schedule.trigger_document == {"expression": "*/10 * * * *"}
            assert stored_schedule.agent_id == first.agent_id
        with database.session_scope() as session:
            from datetime import UTC, datetime

            from agent.concurrency import ScheduleConcurrencyService
            from agent.dispatch import DispatchLayer, TaskSubmission

            class _AcceptScheduled:
                def validate_input(
                    self, task_type: str, version: int, input_document: object
                ) -> None:
                    return None

            dispatch = DispatchLayer(session, _AcceptScheduled())
            first_scheduled_task = dispatch.enqueue(
                TaskSubmission(
                    agent_id=first.agent_id,
                    task_type="example.echo",
                    task_type_version=1,
                    input_document={"message": "lease-one"},
                    source_kind="schedule",
                    schedule_id=schedule.schedule_id,
                    scheduled_for=datetime(2026, 12, 22, 12, 10, tzinfo=UTC),
                )
            )
            second_scheduled_task = dispatch.enqueue(
                TaskSubmission(
                    agent_id=first.agent_id,
                    task_type="example.echo",
                    task_type_version=1,
                    input_document={"message": "lease-two"},
                    source_kind="schedule",
                    schedule_id=schedule.schedule_id,
                    scheduled_for=datetime(2026, 12, 22, 12, 11, tzinfo=UTC),
                )
            )

        barrier = Barrier(2)

        def _try_acquire(task_id):
            barrier.wait()
            with database.session_scope() as concurrent_session:
                return ScheduleConcurrencyService(concurrent_session).acquire(
                    schedule.schedule_id, task_id
                )

        with ThreadPoolExecutor(max_workers=2) as executor:
            leases = list(
                executor.map(
                    _try_acquire,
                    [first_scheduled_task.task_id, second_scheduled_task.task_id],
                )
            )
        winners = [lease for lease in leases if lease is not None]
        assert len(winners) == 1

        with database.session_scope() as session:
            assert ScheduleConcurrencyService(session).release(winners[0])

        from agent.db.models import Task
        from agent.dispatch import (
            DispatchLayer,
            TaskSubmission,
            schedule_occurrence_key,
        )

        duplicate_instant = datetime(2026, 12, 22, 12, 12, tzinfo=UTC)
        duplicate_key = schedule_occurrence_key(
            str(schedule.schedule_id), duplicate_instant
        )
        duplicate_barrier = Barrier(2)

        class _AcceptDuplicate:
            def validate_input(
                self, task_type: str, version: int, input_document: object
            ) -> None:
                assert (task_type, version) == ("example.echo", 1)

        def _enqueue_same_occurrence():
            duplicate_barrier.wait()
            with database.session_scope() as concurrent_session:
                return DispatchLayer(concurrent_session, _AcceptDuplicate()).enqueue(
                    TaskSubmission(
                        agent_id=first.agent_id,
                        task_type="example.echo",
                        task_type_version=1,
                        input_document={"message": "concurrent duplicate"},
                        source_kind="schedule",
                        schedule_id=schedule.schedule_id,
                        scheduled_for=duplicate_instant,
                    )
                )

        with ThreadPoolExecutor(max_workers=2) as executor:
            duplicate_tasks = list(
                executor.map(lambda _: _enqueue_same_occurrence(), range(2))
            )
        assert duplicate_tasks[0].task_id == duplicate_tasks[1].task_id
        assert duplicate_tasks[0].idempotency_key == duplicate_key
        with database.session_scope() as session:
            duplicate_count = session.scalar(
                select(func.count())
                .select_from(Task)
                .where(Task.idempotency_key == duplicate_key)
            )
            assert duplicate_count == 1

        with database.session_scope() as session:
            stopped = AgentLifecycleService(session).stop_agent(first.agent_id)
            assert stopped.status == "disabled" and stopped.cancellation_requested
        with database.session_scope() as session:
            archived = AgentLifecycleService(session).archive_agent(first.agent_id)
            assert archived.status == "archived"
            assert archived.archived_at == archived.updated_at
        with database.session_scope() as session:
            registry = AgentRegistry(session)
            assert [item.agent_id for item in registry.list_agents()] == [
                second.agent_id
            ]
            assert len(registry.list_agents(include_archived=True)) == 2
            assert registry.get_agent(first.agent_id).configuration.revision == 2

        command.downgrade(config, "base")
        assert inspect(engine).get_table_names(schema="public") == ["alembic_version"]
        with engine.connect() as connection:
            assert (
                connection.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).all()
                == []
            )
        command.upgrade(config, "head")
        assert set(inspect(engine).get_table_names(schema="public")) == {
            "alembic_version",
            "agents",
            "agent_configs",
            "queue_counters",
            "tasks",
            "schedules",
            "schedule_concurrency_locks",
            "schedule_recovery_cursors",
        }
        with engine.connect() as connection:
            assert (
                connection.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one()
                == ALEMBIC_HEAD
            )
    finally:
        database.dispose()
        engine.dispose()
