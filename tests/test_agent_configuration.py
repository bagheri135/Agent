from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import update

from agent.configuration import (
    AgentConfigurationService,
    ConfigurationReadOnlyError,
    ConfigurationRevisionConflictError,
    ConfigurationValidationError,
)
from agent.db.models import Agent, AgentConfig
from agent.db.session import Database
from agent.registry import AgentNotFoundError, AgentRegistry

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def database(tmp_path: Path):
    database_path = tmp_path / "configuration.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")

    db = Database(database_url)
    try:
        yield db
    finally:
        db.dispose()


def _create_agent(database, name="Config Agent"):
    with database.session_scope() as session:
        return AgentRegistry(session).register_agent(name)


def test_reads_initial_configuration_without_mutating_it(database):
    created = _create_agent(database)
    with database.session_scope() as session:
        service = AgentConfigurationService(session)
        first = service.get_configuration(created.agent_id)
        second = service.get_configuration(created.agent_id)

    assert first.agent_id == created.agent_id
    assert first.schema_version == 1
    assert first.revision == 1
    assert first.document == {
        "execution_mode": "deterministic",
        "capabilities": [],
        "permissions": [],
        "task_defaults": {},
    }
    assert second == first


def test_updates_complete_document_and_increments_revision_atomically(database):
    created = _create_agent(database)
    document = {
        "execution_mode": "model_assisted",
        "model_provider": {
            "provider": "local",
            "model": "example-model",
            "parameters": {"temperature": 0.2},
        },
        "capabilities": ["files.read", "tasks.create"],
        "permissions": [],
        "task_defaults": {"priority": 4, "max_attempts": 5, "timeout_seconds": 900},
    }

    with database.session_scope() as session:
        updated = AgentConfigurationService(session).update_configuration(
            created.agent_id, expected_revision=1, document=document
        )

    assert updated.revision == 2
    assert updated.document == document
    assert updated.updated_at > created.updated_at

    with database.session_scope() as session:
        agent = session.get(Agent, str(created.agent_id))
        config = session.get(AgentConfig, str(created.agent_id))
        assert agent.updated_at == config.updated_at
        assert config.revision == 2
        assert config.config_document == document


def test_missing_optional_keys_receive_defaults_on_write(database):
    created = _create_agent(database)
    with database.session_scope() as session:
        updated = AgentConfigurationService(session).update_configuration(
            created.agent_id,
            expected_revision=1,
            document={"execution_mode": "mixed"},
        )

    assert updated.document == {
        "execution_mode": "mixed",
        "capabilities": [],
        "permissions": [],
        "task_defaults": {},
    }


@pytest.mark.parametrize(
    ("document", "path", "rule"),
    [
        ({"execution_mode": "unknown"}, "execution_mode", "execution_mode.unsupported"),
        ({"execution_mode": None}, "execution_mode", "execution_mode.unsupported"),
        ({"unexpected": True}, "$", "document.unknown_key"),
        (
            {"model_provider": {"provider": "local", "model": "x"}},
            "model_provider",
            "model_provider.forbidden_for_deterministic",
        ),
        (
            {"execution_mode": "model_assisted", "model_provider": {"provider": "", "model": "x"}},
            "model_provider.provider",
            "model_provider.required_string",
        ),
        (
            {"capabilities": ["files.read", "files.read"]},
            "capabilities[1]",
            "capabilities.duplicate",
        ),
        (
            {"capabilities": [" files.read"]},
            "capabilities[0]",
            "capabilities.identifier_required",
        ),
        (
            {"permissions": [{"action": "files.read"}]},
            "permissions",
            "permissions.grant_contract_deferred",
        ),
        (
            {"task_defaults": {"priority": 6}},
            "task_defaults.priority",
            "task_defaults.out_of_range",
        ),
        (
            {"task_defaults": {"max_attempts": True}},
            "task_defaults.max_attempts",
            "task_defaults.out_of_range",
        ),
        (
            {"task_defaults": {"timeout_seconds": 0}},
            "task_defaults.timeout_seconds",
            "task_defaults.out_of_range",
        ),
        ({"task_defaults": {"unknown": 1}}, "task_defaults", "task_defaults.unknown_key"),
        (
            {
                "execution_mode": "model_assisted",
                "model_provider": {
                    "provider": "local",
                    "model": "x",
                    "parameters": {"api_key": "redacted"},
                },
            },
            "model_provider.parameters",
            "secrets.raw_credentials_forbidden",
        ),
        (
            {
                "execution_mode": "model_assisted",
                "model_provider": {
                    "provider": "local",
                    "model": "x",
                    "parameters": {"nullable": None},
                },
            },
            "model_provider.parameters",
            "json.null_not_allowed",
        ),
        (
            {
                "execution_mode": "model_assisted",
                "model_provider": {
                    "provider": "local",
                    "model": "x",
                    "parameters": {"endpoint": "https://example.invalid"},
                },
            },
            "model_provider.parameters",
            "json.string_parameter_not_allowed",
        ),
        ({"revision": 99}, "$", "document.unknown_key"),
    ],
)
def test_invalid_documents_are_rejected_without_persisting(database, document, path, rule):
    created = _create_agent(database)
    with pytest.raises(ConfigurationValidationError) as caught:
        with database.session_scope() as session:
            AgentConfigurationService(session).update_configuration(
                created.agent_id, expected_revision=1, document=document
            )

    assert any(issue.field_path == path and issue.rule_id == rule for issue in caught.value.issues)
    with database.session_scope() as session:
        config = session.get(AgentConfig, str(created.agent_id))
        agent = session.get(Agent, str(created.agent_id))
        assert config.revision == 1
        assert config.config_document == {
            "execution_mode": "deterministic",
            "capabilities": [],
            "permissions": [],
            "task_defaults": {},
        }
        assert agent.updated_at == created.updated_at


def test_stale_revision_is_rejected_without_partial_timestamp_update(database):
    created = _create_agent(database)
    with database.session_scope() as session:
        first = AgentConfigurationService(session).update_configuration(
            created.agent_id,
            expected_revision=1,
            document={"task_defaults": {"priority": 2}},
        )

    with pytest.raises(ConfigurationRevisionConflictError):
        with database.session_scope() as session:
            AgentConfigurationService(session).update_configuration(
                created.agent_id,
                expected_revision=1,
                document={"task_defaults": {"priority": 5}},
            )

    with database.session_scope() as session:
        agent = session.get(Agent, str(created.agent_id))
        config = session.get(AgentConfig, str(created.agent_id))
        assert config.revision == 2
        assert config.config_document["task_defaults"] == {"priority": 2}
        assert agent.updated_at == first.updated_at


def test_archived_agent_configuration_is_read_only(database):
    created = _create_agent(database)
    with database.session_scope() as session:
        session.execute(
            update(Agent)
            .where(Agent.agent_id == str(created.agent_id))
            .values(status="archived", archived_at=datetime.now(UTC))
        )

    with pytest.raises(ConfigurationReadOnlyError):
        with database.session_scope() as session:
            AgentConfigurationService(session).update_configuration(
                created.agent_id,
                expected_revision=1,
                document={"task_defaults": {"priority": 2}},
            )

    with database.session_scope() as session:
        config = session.get(AgentConfig, str(created.agent_id))
        assert config.revision == 1


def test_unknown_agent_is_rejected(database):
    with database.session_scope() as session:
        with pytest.raises(AgentNotFoundError):
            AgentConfigurationService(session).get_configuration(
                "00000000-0000-0000-0000-000000000001"
            )


def test_configuration_is_independent_per_agent(database):
    first = _create_agent(database, "First")
    second = _create_agent(database, "Second")

    with database.session_scope() as session:
        AgentConfigurationService(session).update_configuration(
            first.agent_id,
            expected_revision=1,
            document={"task_defaults": {"priority": 5}},
        )

    with database.session_scope() as session:
        first_config = AgentConfigurationService(session).get_configuration(first.agent_id)
        second_config = AgentConfigurationService(session).get_configuration(second.agent_id)

    assert first_config.revision == 2
    assert first_config.document["task_defaults"] == {"priority": 5}
    assert second_config.revision == 1
    assert second_config.document["task_defaults"] == {}


def test_unknown_field_names_are_not_echoed(database):
    created = _create_agent(database)
    with pytest.raises(ConfigurationValidationError) as caught:
        with database.session_scope() as session:
            AgentConfigurationService(session).update_configuration(
                created.agent_id,
                expected_revision=1,
                document={"secret-material-that-must-not-echo": True},
            )

    assert "secret-material-that-must-not-echo" not in str(caught.value)
