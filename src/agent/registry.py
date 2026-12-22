"""Transactional Agent Registry operations."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import unicodedata
from uuid import UUID, uuid4

from sqlalchemy import Select, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agent.db.models import Agent, AgentConfig


class AgentRegistryError(Exception):
    """Base class for Registry domain errors."""


class AgentValidationError(AgentRegistryError, ValueError):
    """Raised when Agent metadata violates the domain contract."""


class AgentNotFoundError(AgentRegistryError, LookupError):
    """Raised when an Agent identifier does not exist."""


class AgentNameConflictError(AgentRegistryError):
    """Raised when an active Agent already owns the normalized name."""


@dataclass(frozen=True, slots=True)
class AgentConfiguration:
    """Current persisted configuration envelope and payload."""

    schema_version: int
    revision: int
    document: dict[str, object]
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class AgentRecord:
    """Immutable Registry read model."""

    agent_id: UUID
    name: str
    description: str
    status: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    configuration: AgentConfiguration


def _normalize_name(value: str) -> tuple[str, str]:
    if not isinstance(value, str):
        raise AgentValidationError("name must be a string")
    name = unicodedata.normalize("NFC", value.strip())
    if not name or len(name) > 100:
        raise AgentValidationError("name must contain 1 to 100 visible characters")
    if any(unicodedata.category(character) in {"Cc", "Cf"} for character in name):
        raise AgentValidationError("name must not contain control or format characters")
    name_key = unicodedata.normalize("NFC", name.casefold())
    return name, name_key


def _validate_description(value: str | None) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise AgentValidationError("description must be a string")
    if len(value) > 1000:
        raise AgentValidationError("description must not exceed 1000 characters")
    return value


def _is_name_conflict(error: IntegrityError) -> bool:
    message = str(error.orig).lower()
    return "agents.name_key" in message or "uq_agents_active_name_key" in message


class AgentRegistry:
    """Create and manage Agent definitions inside a caller-owned Session.

    The caller must use Database.session_scope() so Agent and its initial
    configuration commit or roll back as one unit of work.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def register_agent(self, name: str, description: str = "") -> AgentRecord:
        """Register a disabled Agent with its schema-version-1 default config."""
        normalized_name, name_key = _normalize_name(name)
        clean_description = _validate_description(description)
        agent_id = str(uuid4())
        now = datetime.now(UTC)
        config_document: dict[str, object] = {
            "execution_mode": "deterministic",
            "capabilities": [],
            "permissions": [],
            "task_defaults": {},
        }

        try:
            # Both foreign keys are deferred. The circular pair makes an Agent
            # without its one-to-one config invalid at transaction commit.
            self._session.execute(
                insert(Agent).values(
                    agent_id=agent_id,
                    config_id=agent_id,
                    name=normalized_name,
                    name_key=name_key,
                    description=clean_description,
                    status="disabled",
                    created_at=now,
                    updated_at=now,
                    archived_at=None,
                )
            )
            self._session.execute(
                insert(AgentConfig).values(
                    agent_id=agent_id,
                    schema_version=1,
                    revision=1,
                    config_document=config_document,
                    updated_at=now,
                )
            )
        except IntegrityError as error:
            if _is_name_conflict(error):
                raise AgentNameConflictError("an active Agent already uses this name") from error
            raise

        return self.get_agent(agent_id)

    def get_agent(self, agent_id: UUID | str) -> AgentRecord:
        """Retrieve one Agent and its current configuration by immutable ID."""
        identifier = _validate_agent_id(agent_id)
        statement: Select[tuple[Agent, AgentConfig]] = (
            select(Agent, AgentConfig)
            .join(AgentConfig, AgentConfig.agent_id == Agent.config_id)
            .where(Agent.agent_id == identifier)
        )
        row = self._session.execute(statement).one_or_none()
        if row is None:
            raise AgentNotFoundError("Agent was not found")
        agent, config = row
        return _to_record(agent, config)

    def list_agents(
        self,
        *,
        include_archived: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AgentRecord]:
        """List Agents in stable creation/ID order."""
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 500:
            raise AgentValidationError("limit must be an integer from 1 to 500")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise AgentValidationError("offset must be a non-negative integer")
        statement = (
            select(Agent, AgentConfig)
            .join(AgentConfig, AgentConfig.agent_id == Agent.config_id)
            .order_by(Agent.created_at, Agent.agent_id)
            .limit(limit)
            .offset(offset)
        )
        if not include_archived:
            statement = statement.where(Agent.status != "archived")
        return [_to_record(agent, config) for agent, config in self._session.execute(statement)]

    def update_agent(
        self,
        agent_id: UUID | str,
        *,
        name: str | None = None,
        description: str | None = None,
    ) -> AgentRecord:
        """Update mutable metadata without changing identity, config, or lifecycle state."""
        identifier = _validate_agent_id(agent_id)
        if name is None and description is None:
            raise AgentValidationError("at least one mutable field must be supplied")

        values: dict[str, object] = {}
        if name is not None:
            normalized_name, name_key = _normalize_name(name)
            values["name"] = normalized_name
            values["name_key"] = name_key
        if description is not None:
            values["description"] = _validate_description(description)

        current = self._session.get(Agent, identifier)
        if current is None:
            raise AgentNotFoundError("Agent was not found")
        if current.status == "archived":
            raise AgentValidationError("archived Agents are read-only")

        values["updated_at"] = max(
            datetime.now(UTC), current.updated_at + timedelta(microseconds=1)
        )

        try:
            result = self._session.execute(
                update(Agent)
                .where(Agent.agent_id == identifier, Agent.status != "archived")
                .values(**values)
            )
        except IntegrityError as error:
            if _is_name_conflict(error):
                raise AgentNameConflictError("an active Agent already uses this name") from error
            raise

        if result.rowcount != 1:
            raise AgentValidationError("Agent changed state; retry the operation")
        return self.get_agent(identifier)


def _validate_agent_id(value: UUID | str) -> str:
    try:
        identifier = value if isinstance(value, UUID) else UUID(value)
    except (ValueError, TypeError, AttributeError) as error:
        raise AgentValidationError("agent_id must be a valid UUID") from error
    return str(identifier)


def _to_record(agent: Agent, config: AgentConfig) -> AgentRecord:
    return AgentRecord(
        agent_id=UUID(agent.agent_id),
        name=agent.name,
        description=agent.description,
        status=agent.status,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
        archived_at=agent.archived_at,
        configuration=AgentConfiguration(
            schema_version=config.schema_version,
            revision=config.revision,
            document=dict(config.config_document),
            updated_at=config.updated_at,
        ),
    )
