"""Atomic lifecycle transitions for persistent Agent definitions."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agent.configuration import AgentConfigurationService
from agent.db.models import Agent
from agent.registry import AgentNotFoundError, _validate_agent_id


class AgentLifecycleError(Exception):
    """Base class for Agent lifecycle failures."""


class AgentInvalidTransitionError(AgentLifecycleError, ValueError):
    """Raised when an Agent is not in the required source state."""


class AgentLifecycleConflictError(AgentLifecycleError):
    """Raised when a concurrent write invalidates a lifecycle transition."""


@dataclass(frozen=True, slots=True)
class AgentLifecycleResult:
    """Immutable result of one accepted lifecycle transition."""

    agent_id: UUID
    previous_status: str
    status: str
    updated_at: datetime
    archived_at: datetime | None
    cancellation_requested: bool = False


class AgentLifecycleService:
    """Apply lifecycle transitions using a caller-owned SQLAlchemy Session.

    All writes must run inside Database.session_scope(). The service never
    commits, rolls back, or closes the caller's Session.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def enable_agent(self, agent_id: UUID | str) -> AgentLifecycleResult:
        """Enable a disabled Agent only after validating its stored configuration."""
        identifier = _validate_agent_id(agent_id)
        observed_updated_at = self._session.scalar(
            select(Agent.updated_at).where(Agent.agent_id == identifier)
        )
        if observed_updated_at is None:
            raise AgentNotFoundError("Agent was not found")
        AgentConfigurationService(self._session).get_configuration(identifier)
        return self._transition(
            identifier,
            expected_status="disabled",
            target_status="enabled",
            action="enable",
            expected_updated_at=observed_updated_at,
        )

    def disable_agent(self, agent_id: UUID | str) -> AgentLifecycleResult:
        """Disable an enabled Agent without requesting cancellation of running work."""
        identifier = _validate_agent_id(agent_id)
        return self._transition(
            identifier,
            expected_status="enabled",
            target_status="disabled",
            action="disable",
        )

    def stop_agent(self, agent_id: UUID | str) -> AgentLifecycleResult:
        """Disable an enabled Agent and return a cooperative-cancellation request.

        The caller/orchestrator must forward cancellation_requested to the
        runtime. Phase 3 has no Execution or Worker persistence/runtime yet.
        """
        identifier = _validate_agent_id(agent_id)
        return self._transition(
            identifier,
            expected_status="enabled",
            target_status="disabled",
            action="stop",
            cancellation_requested=True,
        )

    def archive_agent(self, agent_id: UUID | str) -> AgentLifecycleResult:
        """Archive a disabled Agent as an irreversible, read-only record.

        The current Phase 3 schema has no Task or Schedule tables, so no
        dependent records can exist yet. When those tables are introduced,
        their finality/inactivity checks must be added to this transition
        before their admission paths are enabled.
        """
        identifier = _validate_agent_id(agent_id)
        return self._transition(
            identifier,
            expected_status="disabled",
            target_status="archived",
            action="archive",
            archive=True,
        )

    def _transition(
        self,
        identifier: str,
        *,
        expected_status: str,
        target_status: str,
        action: str,
        archive: bool = False,
        cancellation_requested: bool = False,
        expected_updated_at: datetime | None = None,
    ) -> AgentLifecycleResult:
        current = self._session.execute(
            select(Agent)
            .where(Agent.agent_id == identifier)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if current is None:
            raise AgentNotFoundError("Agent was not found")
        if current.status != expected_status:
            raise AgentInvalidTransitionError(
                f"cannot {action} Agent in state {current.status!r}; expected {expected_status!r}"
            )
        if expected_updated_at is not None and current.updated_at != expected_updated_at:
            raise AgentLifecycleConflictError(
                f"Agent changed while attempting to {action}; reload and retry"
            )

        observed_updated_at = expected_updated_at or current.updated_at
        now = max(datetime.now(UTC), current.updated_at + timedelta(microseconds=1))
        values: dict[str, object] = {
            "status": target_status,
            "updated_at": now,
        }
        if archive:
            values["archived_at"] = now

        result = self._session.execute(
            update(Agent)
            .where(
                Agent.agent_id == identifier,
                Agent.status == expected_status,
                Agent.updated_at == observed_updated_at,
            )
            .values(**values)
        )
        if result.rowcount != 1:
            raise AgentLifecycleConflictError(
                f"Agent changed while attempting to {action}; reload and retry"
            )

        return AgentLifecycleResult(
            agent_id=UUID(identifier),
            previous_status=expected_status,
            status=target_status,
            updated_at=now,
            archived_at=now if archive else None,
            cancellation_requested=cancellation_requested,
        )
