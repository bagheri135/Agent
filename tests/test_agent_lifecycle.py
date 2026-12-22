from datetime import UTC, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, update

from agent.configuration import AgentConfigurationService, ConfigurationValidationError
from agent.db.models import Agent, AgentConfig
from agent.db.session import Database
from agent.lifecycle import (
    AgentInvalidTransitionError,
    AgentLifecycleConflictError,
    AgentLifecycleService,
)
from agent.registry import AgentNotFoundError, AgentRegistry

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def database(tmp_path: Path):
    database_path = tmp_path / "lifecycle.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")

    db = Database(database_url)
    try:
        yield db
    finally:
        db.dispose()


def register_agent(database, name: str = "Lifecycle Agent"):
    with database.session_scope() as session:
        return AgentRegistry(session).register_agent(name)


def read_agent(database, agent_id):
    with database.session_scope() as session:
        return AgentRegistry(session).get_agent(agent_id)


def test_enable_validates_configuration_and_updates_lifecycle_atomically(database):
    created = register_agent(database)

    with database.session_scope() as session:
        result = AgentLifecycleService(session).enable_agent(created.agent_id)

    stored = read_agent(database, created.agent_id)
    assert result.previous_status == "disabled"
    assert result.status == "enabled"
    assert result.cancellation_requested is False
    assert stored.status == "enabled"
    assert stored.updated_at == result.updated_at
    assert stored.archived_at is None
    assert stored.configuration.revision == 1


def test_enable_rejects_invalid_stored_configuration_without_mutation(database):
    created = register_agent(database)

    with database.session_scope() as session:
        session.execute(
            update(AgentConfig)
            .where(AgentConfig.agent_id == str(created.agent_id))
            .values(
                config_document={
                    "execution_mode": "unsupported",
                    "capabilities": [],
                    "permissions": [],
                    "task_defaults": {},
                }
            )
        )

    before = read_agent(database, created.agent_id)
    with pytest.raises(ConfigurationValidationError):
        with database.session_scope() as session:
            AgentLifecycleService(session).enable_agent(created.agent_id)

    after = read_agent(database, created.agent_id)
    assert after.status == "disabled"
    assert after.updated_at == before.updated_at
    assert after.configuration.revision == before.configuration.revision


def test_enable_rejects_agent_change_after_configuration_validation(database, monkeypatch):
    created = register_agent(database)
    original_get = AgentConfigurationService.get_configuration

    def get_then_change(service, agent_id):
        record = original_get(service, agent_id)
        observed_updated_at = service._session.scalar(
            select(Agent.updated_at).where(Agent.agent_id == str(agent_id))
        )
        service._session.execute(
            update(Agent)
            .where(Agent.agent_id == str(agent_id))
            .values(updated_at=observed_updated_at + timedelta(microseconds=1))
        )
        return record

    monkeypatch.setattr(AgentConfigurationService, "get_configuration", get_then_change)
    with pytest.raises(AgentLifecycleConflictError):
        with database.session_scope() as session:
            AgentLifecycleService(session).enable_agent(created.agent_id)

    assert read_agent(database, created.agent_id).status == "disabled"


def test_disable_stops_new_work_without_requesting_cancellation(database):
    created = register_agent(database)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(created.agent_id)

    with database.session_scope() as session:
        result = AgentLifecycleService(session).disable_agent(created.agent_id)

    assert result.previous_status == "enabled"
    assert result.status == "disabled"
    assert result.cancellation_requested is False
    assert read_agent(database, created.agent_id).status == "disabled"


def test_stop_disables_and_returns_cooperative_cancellation_request(database):
    created = register_agent(database)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(created.agent_id)

    with database.session_scope() as session:
        result = AgentLifecycleService(session).stop_agent(created.agent_id)

    assert result.previous_status == "enabled"
    assert result.status == "disabled"
    assert result.cancellation_requested is True
    assert read_agent(database, created.agent_id).status == "disabled"


@pytest.mark.parametrize(
    ("operation", "initial_status"),
    [
        ("enable", "enabled"),
        ("disable", "disabled"),
        ("stop", "disabled"),
        ("archive", "enabled"),
    ],
)
def test_invalid_transition_is_rejected_without_mutation(database, operation, initial_status):
    created = register_agent(database)
    if initial_status == "enabled":
        with database.session_scope() as session:
            AgentLifecycleService(session).enable_agent(created.agent_id)

    before = read_agent(database, created.agent_id)
    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            service = AgentLifecycleService(session)
            getattr(service, f"{operation}_agent")(created.agent_id)

    after = read_agent(database, created.agent_id)
    assert after.status == before.status
    assert after.updated_at == before.updated_at
    assert after.archived_at == before.archived_at
    assert after.configuration.revision == before.configuration.revision


def test_archive_requires_disabled_state_and_sets_terminal_timestamps(database):
    created = register_agent(database)
    with database.session_scope() as session:
        enabled = AgentLifecycleService(session).enable_agent(created.agent_id)
    assert enabled.status == "enabled"

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).archive_agent(created.agent_id)

    with database.session_scope() as session:
        AgentLifecycleService(session).disable_agent(created.agent_id)

    with database.session_scope() as session:
        archived = AgentLifecycleService(session).archive_agent(created.agent_id)

    stored = read_agent(database, created.agent_id)
    assert archived.previous_status == "disabled"
    assert archived.status == "archived"
    assert archived.archived_at == archived.updated_at
    assert stored.status == "archived"
    assert stored.archived_at == archived.archived_at
    assert stored.updated_at == archived.updated_at
    assert stored.created_at.tzinfo == UTC
    assert stored.updated_at > created.updated_at

    with database.session_scope() as session:
        replacement = AgentRegistry(session).register_agent("Lifecycle Agent")
    assert replacement.agent_id != created.agent_id


def test_archived_agent_cannot_be_reenabled_or_modified(database):
    created = register_agent(database)
    with database.session_scope() as session:
        AgentLifecycleService(session).archive_agent(created.agent_id)

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).enable_agent(created.agent_id)

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).disable_agent(created.agent_id)

    with pytest.raises(AgentInvalidTransitionError):
        with database.session_scope() as session:
            AgentLifecycleService(session).archive_agent(created.agent_id)


def test_unknown_agent_is_rejected(database):
    with pytest.raises(AgentNotFoundError):
        with database.session_scope() as session:
            AgentLifecycleService(session).enable_agent("00000000-0000-0000-0000-000000000001")


def test_second_session_cannot_repeat_transition_after_commit(database):
    created = register_agent(database)
    first = database.session_factory()
    second = database.session_factory()
    try:
        service_one = AgentLifecycleService(first)
        service_two = AgentLifecycleService(second)
        service_one.enable_agent(created.agent_id)
        first.commit()

        with pytest.raises(AgentInvalidTransitionError):
            service_two.enable_agent(created.agent_id)
    finally:
        first.close()
        second.close()


def test_rejected_transition_does_not_abort_outer_unit_of_work(database):
    created = register_agent(database)
    with database.session_scope() as session:
        service = AgentLifecycleService(session)
        service.enable_agent(created.agent_id)
        with pytest.raises(AgentInvalidTransitionError):
            service.enable_agent(created.agent_id)
    assert read_agent(database, created.agent_id).status == "enabled"
