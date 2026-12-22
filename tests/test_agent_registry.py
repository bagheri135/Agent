from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, update

from agent.db.models import Agent, AgentConfig
from agent.db.session import Database
from agent.registry import (
    AgentNameConflictError,
    AgentNotFoundError,
    AgentRegistry,
    AgentValidationError,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def database(tmp_path: Path):
    database_path = tmp_path / "registry.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")

    db = Database(database_url)
    try:
        yield db
    finally:
        db.dispose()


def test_registration_persists_agent_and_default_configuration_atomically(database):
    with database.session_scope() as session:
        created = AgentRegistry(session).register_agent("  Research Agent  ", "first agent")

    assert created.name == "Research Agent"
    assert created.description == "first agent"
    assert created.status == "disabled"
    assert created.agent_id.version == 4
    assert created.created_at.tzinfo == UTC
    assert created.updated_at.tzinfo == UTC
    assert created.configuration.schema_version == 1
    assert created.configuration.revision == 1
    assert created.configuration.document == {
        "execution_mode": "deterministic",
        "capabilities": [],
        "permissions": [],
        "task_defaults": {},
    }

    with database.session_scope() as session:
        assert session.scalar(select(Agent).where(Agent.agent_id == str(created.agent_id)))
        assert session.scalar(
            select(AgentConfig).where(AgentConfig.agent_id == str(created.agent_id))
        )


def test_normalized_uniqueness_and_archived_name_reuse(database):
    with database.session_scope() as session:
        first = AgentRegistry(session).register_agent("Café")

    with pytest.raises(AgentNameConflictError):
        with database.session_scope() as session:
            AgentRegistry(session).register_agent("  CAFE\u0301 ")

    with database.session_scope() as session:
        session.execute(
            update(Agent)
            .where(Agent.agent_id == str(first.agent_id))
            .values(status="archived", archived_at=datetime.now(UTC))
        )

    with database.session_scope() as session:
        second = AgentRegistry(session).register_agent("CAFÉ")

    assert second.agent_id != first.agent_id
    assert second.name == "CAFÉ"
    assert second.status == "disabled"


def test_update_changes_only_mutable_metadata(database):
    with database.session_scope() as session:
        created = AgentRegistry(session).register_agent("Original")

    with database.session_scope() as session:
        updated = AgentRegistry(session).update_agent(
            created.agent_id,
            name="Renamed",
            description="updated description",
        )

    assert updated.agent_id == created.agent_id
    assert updated.name == "Renamed"
    assert updated.description == "updated description"
    assert updated.status == "disabled"
    assert updated.configuration.revision == 1
    assert updated.created_at == created.created_at
    assert updated.updated_at >= created.updated_at


def test_registration_rolls_back_agent_and_configuration_together(database):
    with pytest.raises(RuntimeError, match="force rollback"):
        with database.session_scope() as session:
            AgentRegistry(session).register_agent("Rollback")
            raise RuntimeError("force rollback")

    with database.session_scope() as session:
        assert session.scalar(select(Agent)) is None
        assert session.scalar(select(AgentConfig)) is None


@pytest.mark.parametrize(
    ("name", "description"),
    [
        ("", ""),
        ("   ", ""),
        ("x" * 101, ""),
        ("bad\nname", ""),
        ("Valid", "x" * 1001),
    ],
)
def test_invalid_metadata_is_rejected(database, name, description):
    with database.session_scope() as session:
        with pytest.raises(AgentValidationError):
            AgentRegistry(session).register_agent(name, description)


def test_archived_agents_are_read_only_and_hidden_by_default(database):
    with database.session_scope() as session:
        created = AgentRegistry(session).register_agent("Archived")

    with database.session_scope() as session:
        session.execute(
            update(Agent)
            .where(Agent.agent_id == str(created.agent_id))
            .values(status="archived", archived_at=datetime.now(UTC))
        )

    with database.session_scope() as session:
        registry = AgentRegistry(session)
        assert registry.list_agents() == []
        assert len(registry.list_agents(include_archived=True)) == 1
        with pytest.raises(AgentValidationError, match="read-only"):
            registry.update_agent(created.agent_id, name="Changed")


def test_unknown_agent_id_is_rejected(database):
    with database.session_scope() as session:
        with pytest.raises(AgentNotFoundError):
            AgentRegistry(session).get_agent("00000000-0000-0000-0000-000000000001")
