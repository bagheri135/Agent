import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from agent.configuration import (
    AgentConfigurationService,
    ConfigurationReadOnlyError,
    ConfigurationValidationError,
)
from agent.db.session import Database
from agent.lifecycle import AgentInvalidTransitionError, AgentLifecycleService
from agent.registry import AgentRegistry, AgentValidationError

ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_HEAD = "0008_execution_history"


def _alembic_config(database_path: Path) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = f"sqlite:///{database_path.as_posix()}"
    return config


def test_migrations_upgrade_downgrade_and_reupgrade_real_database_file(tmp_path: Path) -> None:
    database_path = tmp_path / "phase3-migrations.db"
    config = _alembic_config(database_path)
    database_url = f"sqlite:///{database_path.as_posix()}"

    command.upgrade(config, "head")
    assert database_path.is_file()

    database = Database(database_url)
    try:
        tables = set(inspect(database.engine).get_table_names())
        assert tables == {
            "alembic_version",
            "agents",
            "agent_configs",
            "queue_counters",
            "tasks",
            "schedules",
            "schedule_concurrency_locks",
            "schedule_recovery_cursors",
            "executions",
        }
    finally:
        database.dispose()

    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            ALEMBIC_HEAD,
        )

    command.downgrade(config, "base")
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert tables == {"alembic_version"}
        assert connection.execute("SELECT version_num FROM alembic_version").fetchall() == []

    command.upgrade(config, "head")
    database = Database(database_url)
    try:
        assert set(inspect(database.engine).get_table_names()) == {
            "alembic_version",
            "agents",
            "agent_configs",
            "queue_counters",
            "tasks",
            "schedules",
            "schedule_concurrency_locks",
            "schedule_recovery_cursors",
            "executions",
        }
    finally:
        database.dispose()

    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            ALEMBIC_HEAD,
        )


@pytest.fixture
def migrated_database(tmp_path: Path):
    database_path = tmp_path / "phase3-workflow.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    command.upgrade(_alembic_config(database_path), "head")
    database = Database(database_url)
    try:
        yield database
    finally:
        database.dispose()


def test_registry_configuration_and_lifecycle_work_together(migrated_database) -> None:
    database = migrated_database

    with database.session_scope() as session:
        registry = AgentRegistry(session)
        first = registry.register_agent("Integration Agent", "initial description")
        second = registry.register_agent("Independent Agent")
        assert registry.get_agent(first.agent_id).configuration.revision == 1
        assert {item.agent_id for item in registry.list_agents()} == {
            first.agent_id,
            second.agent_id,
        }

    with database.session_scope() as session:
        updated = AgentRegistry(session).update_agent(
            first.agent_id,
            name="Renamed Integration Agent",
            description="updated description",
        )
    assert updated.name == "Renamed Integration Agent"
    assert updated.description == "updated description"
    assert updated.status == "disabled"

    with database.session_scope() as session:
        changed_config = AgentConfigurationService(session).update_configuration(
            first.agent_id,
            expected_revision=1,
            document={"task_defaults": {"priority": 4}},
        )
    assert changed_config.revision == 2
    assert changed_config.document == {
        "execution_mode": "deterministic",
        "capabilities": [],
        "permissions": [],
        "task_defaults": {"priority": 4},
    }

    with pytest.raises(ConfigurationValidationError):
        with database.session_scope() as session:
            AgentConfigurationService(session).update_configuration(
                first.agent_id,
                expected_revision=2,
                document={"unsupported_field": True},
            )

    with database.session_scope() as session:
        first_config = AgentConfigurationService(session).get_configuration(first.agent_id)
        second_config = AgentConfigurationService(session).get_configuration(second.agent_id)
    assert first_config.revision == 2
    assert first_config.document["task_defaults"] == {"priority": 4}
    assert second_config.revision == 1
    assert second_config.document["task_defaults"] == {}

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).disable_agent(first.agent_id)

    with database.session_scope() as session:
        enabled = AgentLifecycleService(session).enable_agent(first.agent_id)
    assert enabled.previous_status == "disabled"
    assert enabled.status == "enabled"
    assert enabled.cancellation_requested is False

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).enable_agent(first.agent_id)

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).archive_agent(first.agent_id)

    with database.session_scope() as session:
        disabled = AgentLifecycleService(session).disable_agent(first.agent_id)
    assert disabled.status == "disabled"
    assert disabled.cancellation_requested is False

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).disable_agent(first.agent_id)

    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(first.agent_id)

    with database.session_scope() as session:
        stopped = AgentLifecycleService(session).stop_agent(first.agent_id)
    assert stopped.previous_status == "enabled"
    assert stopped.status == "disabled"
    assert stopped.cancellation_requested is True

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).stop_agent(first.agent_id)

    with database.session_scope() as session:
        archived = AgentLifecycleService(session).archive_agent(first.agent_id)
    assert archived.previous_status == "disabled"
    assert archived.status == "archived"
    assert archived.archived_at == archived.updated_at

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).archive_agent(first.agent_id)

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).enable_agent(first.agent_id)

    with pytest.raises(AgentValidationError, match="read-only"):
        with database.session_scope() as session:
            AgentRegistry(session).update_agent(first.agent_id, name="Cannot Rename")

    with pytest.raises(ConfigurationReadOnlyError):
        with database.session_scope() as session:
            AgentConfigurationService(session).update_configuration(
                first.agent_id,
                expected_revision=2,
                document={"task_defaults": {"priority": 3}},
            )

    with database.session_scope() as session:
        registry = AgentRegistry(session)
        assert [item.agent_id for item in registry.list_agents()] == [second.agent_id]
        archived_records = registry.list_agents(include_archived=True)
        assert {item.agent_id for item in archived_records} == {
            first.agent_id,
            second.agent_id,
        }
        archived_record = registry.get_agent(first.agent_id)

    assert archived_record.status == "archived"
    assert archived_record.configuration.revision == 2
