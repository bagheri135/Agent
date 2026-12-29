"""Agent management and configuration endpoints (`p7-agent-api`)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agent.api.auth import SCOPE_AGENTS_READ, SCOPE_AGENTS_WRITE, ApiPrincipal, require_scope
from agent.api.deps import get_session
from agent.api.errors import ApiError
from agent.configuration import (
    AgentConfigurationRecord,
    AgentConfigurationService,
    ConfigurationReadOnlyError,
    ConfigurationRevisionConflictError,
    ConfigurationValidationError,
)
from agent.db.models import Agent
from agent.lifecycle import (
    AgentInvalidTransitionError,
    AgentLifecycleConflictError,
    AgentLifecycleService,
)
from agent.registry import (
    AgentNameConflictError,
    AgentNotFoundError,
    AgentRecord,
    AgentRegistry,
    AgentValidationError,
)
from agent.secrets import redact

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])

AgentStatus = Literal["disabled", "enabled", "archived"]
AgentTransitionAction = Literal["enable", "disable", "stop", "archive"]


class AgentConfigResponse(BaseModel):
    """Persisted Agent configuration envelope with redacted payload."""

    schema_version: int
    revision: int
    document: dict[str, Any]
    updated_at: datetime


class AgentResponse(BaseModel):
    """Read model for a registered Agent."""

    agent_id: str
    name: str
    description: str
    status: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    configuration: AgentConfigResponse


class AgentListResponse(BaseModel):
    """Paginated list of Agents."""

    items: list[AgentResponse]
    total: int
    limit: int
    offset: int


class CreateAgentRequest(BaseModel):
    """Payload for registering a new Agent."""

    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field("", max_length=1000)


class UpdateAgentRequest(BaseModel):
    """Payload for updating mutable Agent metadata."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)


class TransitionAgentRequest(BaseModel):
    """Payload for an Agent lifecycle state transition."""

    action: AgentTransitionAction


class TransitionAgentResponse(BaseModel):
    """Result of an accepted lifecycle state transition."""

    agent_id: str
    previous_status: str
    status: str
    updated_at: datetime
    archived_at: datetime | None
    cancellation_requested: bool


class UpdateAgentConfigRequest(BaseModel):
    """Optimistic-concurrency replacement payload for Agent configuration."""

    expected_revision: int = Field(..., ge=1)
    document: dict[str, Any]


def _serialize_config(
    schema_version: int,
    revision: int,
    document: dict[str, Any],
    updated_at: datetime,
) -> AgentConfigResponse:
    safe_doc = redact(document)
    return AgentConfigResponse(
        schema_version=schema_version,
        revision=revision,
        document=safe_doc if isinstance(safe_doc, dict) else {},
        updated_at=updated_at,
    )


def _serialize_agent(record: AgentRecord) -> AgentResponse:
    return AgentResponse(
        agent_id=str(record.agent_id),
        name=record.name,
        description=record.description,
        status=record.status,
        created_at=record.created_at,
        updated_at=record.updated_at,
        archived_at=record.archived_at,
        configuration=_serialize_config(
            record.configuration.schema_version,
            record.configuration.revision,
            record.configuration.document,
            record.configuration.updated_at,
        ),
    )


def _serialize_config_record(record: AgentConfigurationRecord) -> AgentConfigResponse:
    return _serialize_config(
        record.schema_version,
        record.revision,
        record.document,
        record.updated_at,
    )


SessionDep = Annotated[Session, Depends(get_session)]
AgentsReadDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_AGENTS_READ))]
AgentsWriteDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_AGENTS_WRITE))]


@router.get("", response_model=AgentListResponse)
def list_agents(
    session: SessionDep,
    _principal: AgentsReadDep,
    state: Annotated[AgentStatus | None, Query()] = None,
    include_archived: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AgentListResponse:
    """List registered Agents with optional state filtering and pagination."""
    registry = AgentRegistry(session)
    if state is not None:
        all_rows = registry.list_agents(include_archived=True, limit=500, offset=0)
        filtered = [row for row in all_rows if row.status == state]
        total = len(filtered)
        page = filtered[offset : offset + limit]
    else:
        count_stmt = select(func.count()).select_from(Agent)
        if not include_archived:
            count_stmt = count_stmt.where(Agent.status != "archived")
        total = int(session.scalar(count_stmt) or 0)
        page = registry.list_agents(
            include_archived=include_archived,
            limit=limit,
            offset=offset,
        )
    return AgentListResponse(
        items=[_serialize_agent(item) for item in page],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=AgentResponse, status_code=status.HTTP_201_CREATED)
def create_agent(
    payload: CreateAgentRequest,
    session: SessionDep,
    _principal: AgentsWriteDep,
) -> AgentResponse:
    """Register a new Agent in the disabled state with default config."""
    try:
        record = AgentRegistry(session).register_agent(payload.name, payload.description)
    except AgentNameConflictError as exc:
        raise ApiError(status_code=409, code="name_conflict", message=str(exc)) from exc
    except AgentValidationError as exc:
        raise ApiError(status_code=422, code="validation_error", message=str(exc)) from exc
    return _serialize_agent(record)


@router.get("/{agent_id}", response_model=AgentResponse)
def get_agent(
    agent_id: UUID,
    session: SessionDep,
    _principal: AgentsReadDep,
) -> AgentResponse:
    """Fetch one Agent and its current configuration."""
    try:
        record = AgentRegistry(session).get_agent(agent_id)
    except AgentNotFoundError as exc:
        raise ApiError(status_code=404, code="not_found", message=str(exc)) from exc
    return _serialize_agent(record)


@router.patch("/{agent_id}", response_model=AgentResponse)
def update_agent(
    agent_id: UUID,
    payload: UpdateAgentRequest,
    session: SessionDep,
    _principal: AgentsWriteDep,
) -> AgentResponse:
    """Update mutable metadata on an active Agent."""
    if payload.name is None and payload.description is None:
        raise ApiError(
            status_code=400,
            code="bad_request",
            message="At least one of name or description must be provided.",
        )
    try:
        record = AgentRegistry(session).update_agent(
            agent_id,
            name=payload.name,
            description=payload.description,
        )
    except AgentNotFoundError as exc:
        raise ApiError(status_code=404, code="not_found", message=str(exc)) from exc
    except AgentNameConflictError as exc:
        raise ApiError(status_code=409, code="name_conflict", message=str(exc)) from exc
    except AgentValidationError as exc:
        raise ApiError(status_code=422, code="validation_error", message=str(exc)) from exc
    return _serialize_agent(record)


@router.post("/{agent_id}/state", response_model=TransitionAgentResponse)
def transition_agent_state(
    agent_id: UUID,
    payload: TransitionAgentRequest,
    session: SessionDep,
    _principal: AgentsWriteDep,
) -> TransitionAgentResponse:
    """Apply an allowed lifecycle transition to an Agent."""
    service = AgentLifecycleService(session)
    actions = {
        "enable": service.enable_agent,
        "disable": service.disable_agent,
        "stop": service.stop_agent,
        "archive": service.archive_agent,
    }
    try:
        result = actions[payload.action](agent_id)
    except AgentNotFoundError as exc:
        raise ApiError(status_code=404, code="not_found", message=str(exc)) from exc
    except (AgentInvalidTransitionError, AgentLifecycleConflictError) as exc:
        raise ApiError(status_code=409, code="invalid_transition", message=str(exc)) from exc
    return TransitionAgentResponse(
        agent_id=str(result.agent_id),
        previous_status=result.previous_status,
        status=result.status,
        updated_at=result.updated_at,
        archived_at=result.archived_at,
        cancellation_requested=result.cancellation_requested,
    )


@router.get("/{agent_id}/config", response_model=AgentConfigResponse)
def get_agent_config(
    agent_id: UUID,
    session: SessionDep,
    _principal: AgentsReadDep,
) -> AgentConfigResponse:
    """Return the active configuration envelope for an Agent."""
    try:
        record = AgentConfigurationService(session).get_configuration(agent_id)
    except AgentNotFoundError as exc:
        raise ApiError(status_code=404, code="not_found", message=str(exc)) from exc
    except ConfigurationValidationError as exc:
        raise ApiError(
            status_code=422,
            code="configuration_invalid",
            message=str(exc),
            details={
                "issues": [
                    {"field_path": issue.field_path, "rule_id": issue.rule_id}
                    for issue in exc.issues
                ]
            },
        ) from exc
    return _serialize_config_record(record)


@router.put("/{agent_id}/config", response_model=AgentConfigResponse)
def update_agent_config(
    agent_id: UUID,
    payload: UpdateAgentConfigRequest,
    session: SessionDep,
    _principal: AgentsWriteDep,
) -> AgentConfigResponse:
    """Replace an Agent's configuration document using optimistic concurrency."""
    try:
        record = AgentConfigurationService(session).update_configuration(
            agent_id,
            expected_revision=payload.expected_revision,
            document=payload.document,
        )
    except AgentNotFoundError as exc:
        raise ApiError(status_code=404, code="not_found", message=str(exc)) from exc
    except ConfigurationRevisionConflictError as exc:
        raise ApiError(status_code=409, code="revision_conflict", message=str(exc)) from exc
    except ConfigurationReadOnlyError as exc:
        raise ApiError(status_code=409, code="agent_read_only", message=str(exc)) from exc
    except ConfigurationValidationError as exc:
        raise ApiError(
            status_code=422,
            code="configuration_invalid",
            message=str(exc),
            details={
                "issues": [
                    {"field_path": issue.field_path, "rule_id": issue.rule_id}
                    for issue in exc.issues
                ]
            },
        ) from exc
    return _serialize_config_record(record)
