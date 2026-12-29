"""SQLAlchemy mappings for the persistent Agent Registry."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    inspect,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator


class Base(DeclarativeBase):
    """Base metadata for Agent domain persistence."""


class UTCDateTime(TypeDecorator[datetime]):
    """Store aware UTC timestamps and restore UTC awareness on SQLite reads."""

    impl = DateTime
    cache_ok = True

    def __init__(self) -> None:
        super().__init__(timezone=True)

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("UTC timestamps must be timezone-aware")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class Agent(Base):
    """A persistent Agent definition; runtime state belongs to Workers."""

    __tablename__ = "agents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["config_id"],
            ["agent_configs.agent_id"],
            name="fk_agents_config",
            deferrable=True,
            initially="DEFERRED",
        ),
        CheckConstraint(
            "status IN ('disabled', 'enabled', 'archived')",
            name="ck_agents_status",
        ),
        CheckConstraint(
            "(status = 'archived' AND archived_at IS NOT NULL) "
            "OR (status != 'archived' AND archived_at IS NULL)",
            name="ck_agents_archived_at",
        ),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="ck_agents_name_length"),
        CheckConstraint("length(description) <= 1000", name="ck_agents_description_length"),
        CheckConstraint("agent_id = config_id", name="ck_agents_config_identity"),
        UniqueConstraint("config_id", name="uq_agents_config_id"),
        Index(
            "uq_agents_active_name_key",
            "name_key",
            unique=True,
            sqlite_where=text("status != 'archived'"),
            postgresql_where=text("status != 'archived'"),
        ),
    )

    agent_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    config_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    name_key: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class AgentConfig(Base):
    """The one current configuration row provisioned with its Agent."""

    __tablename__ = "agent_configs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["agent_id"],
            ["agents.agent_id"],
            name="fk_agent_configs_agent",
            deferrable=True,
            initially="DEFERRED",
        ),
        CheckConstraint("schema_version = 1", name="ck_agent_configs_schema_version"),
        CheckConstraint("revision >= 1", name="ck_agent_configs_revision"),
    )

    agent_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    config_document: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class QueueCounter(Base):
    """Database-backed monotonic allocator for durable queue sequence numbers."""

    __tablename__ = "queue_counters"
    __table_args__ = (
        CheckConstraint("counter_id = 1", name="ck_queue_counters_singleton"),
        CheckConstraint("value >= 0", name="ck_queue_counters_value"),
    )

    counter_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    value: Mapped[int] = mapped_column(Integer, nullable=False)


class Task(Base):
    """Durable logical Task and its queue-admission state."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("source_kind IN ('manual', 'schedule')", name="ck_tasks_source_kind"),
        CheckConstraint(
            "(source_kind = 'manual' AND schedule_id IS NULL AND scheduled_for IS NULL) "
            "OR (source_kind = 'schedule' AND schedule_id IS NOT NULL "
            "AND scheduled_for IS NOT NULL)",
            name="ck_tasks_source_shape",
        ),
        CheckConstraint(
            "status IN ('pending', 'queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_tasks_status",
        ),
        CheckConstraint("priority BETWEEN 1 AND 5", name="ck_tasks_priority"),
        CheckConstraint("task_type_version >= 1", name="ck_tasks_type_version"),
        CheckConstraint("timeout_seconds BETWEEN 1 AND 86400", name="ck_tasks_timeout"),
        CheckConstraint("attempts_used >= 0", name="ck_tasks_attempts_used"),
        CheckConstraint(
            "(status = 'queued' AND queue_seq IS NOT NULL) OR "
            "(status != 'queued' AND queue_seq IS NULL)",
            name="ck_tasks_queue_sequence_state",
        ),
        CheckConstraint(
            "(status = 'succeeded' AND output_document IS NOT NULL) OR "
            "(status != 'succeeded' AND output_document IS NULL)",
            name="ck_tasks_output_state",
        ),
        CheckConstraint(
            "next_attempt_at IS NULL OR status = 'queued'",
            name="ck_tasks_next_attempt_state",
        ),
        ForeignKeyConstraint(
            ["agent_id"], ["agents.agent_id"], name="fk_tasks_agent", ondelete="RESTRICT"
        ),
        Index(
            "uq_tasks_queued_queue_seq",
            "queue_seq",
            unique=True,
            sqlite_where=text("status = 'queued'"),
            postgresql_where=text("status = 'queued'"),
        ),
        Index("ix_tasks_dispatch_order", "status", "priority", "queue_seq"),
        Index("ix_tasks_agent_status", "agent_id", "status"),
        Index("ix_tasks_created_at", "created_at"),
        Index(
            "uq_tasks_idempotency_key",
            "idempotency_key",
            unique=True,
            sqlite_where=text("idempotency_key IS NOT NULL"),
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    task_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    schedule_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    scheduled_for: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    task_type: Mapped[str] = mapped_column(String(200), nullable=False)
    task_type_version: Mapped[int] = mapped_column(Integer, nullable=False)
    input_document: Mapped[Any] = mapped_column(JSON, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    retry_policy: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    attempts_used: Mapped[int] = mapped_column(Integer, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    queue_seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_document: Mapped[Any | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    idempotency_payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class Execution(Base):
    """Append-only outcome and timing record for one Task attempt."""

    __tablename__ = "executions"
    __table_args__ = (
        CheckConstraint("attempt_number >= 1", name="ck_executions_attempt_number"),
        CheckConstraint(
            "state IN ('running', 'succeeded', 'failed', 'cancelled')",
            name="ck_executions_state",
        ),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_executions_duration_ms",
        ),
        CheckConstraint(
            "(state = 'running' AND finished_at IS NULL AND duration_ms IS NULL "
            "AND result_document IS NULL AND error_document IS NULL "
            "AND cancellation_requested_at IS NULL AND cancellation_requested_by IS NULL) "
            "OR (state = 'succeeded' AND finished_at IS NOT NULL AND duration_ms IS NOT NULL "
            "AND result_document IS NOT NULL AND error_document IS NULL "
            "AND cancellation_requested_at IS NULL AND cancellation_requested_by IS NULL) "
            "OR (state = 'failed' AND finished_at IS NOT NULL AND duration_ms IS NOT NULL "
            "AND result_document IS NULL AND error_document IS NOT NULL "
            "AND cancellation_requested_at IS NULL AND cancellation_requested_by IS NULL) "
            "OR (state = 'cancelled' AND finished_at IS NOT NULL AND duration_ms IS NOT NULL "
            "AND result_document IS NULL AND error_document IS NULL "
            "AND cancellation_requested_at IS NOT NULL "
            "AND cancellation_requested_by IS NOT NULL)",
            name="ck_executions_outcome_shape",
        ),
        CheckConstraint(
            "finished_at IS NULL OR started_at <= finished_at",
            name="ck_executions_time_order",
        ),
        ForeignKeyConstraint(
            ["task_id"],
            ["tasks.task_id"],
            name="fk_executions_task",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("task_id", "attempt_number", name="uq_executions_task_attempt"),
        Index(
            "uq_executions_active_task",
            "task_id",
            unique=True,
            sqlite_where=text("state = 'running'"),
            postgresql_where=text("state = 'running'"),
        ),
        Index("ix_executions_task_created_at", "task_id", "created_at"),
    )

    execution_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(36), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    worker_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result_document: Mapped[Any | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    error_document: Mapped[dict[str, Any] | None] = mapped_column(
        JSON(none_as_null=True), nullable=True
    )
    cancellation_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    cancellation_requested_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


_FINAL_EXECUTION_STATES = frozenset({"succeeded", "failed", "cancelled"})


@event.listens_for(Execution, "before_update")
def _prevent_final_execution_update(
    _mapper: object, _connection: object, target: Execution
) -> None:
    """Allow one running-to-final transition; reject all later outcome rewrites."""
    history = inspect(target).attrs.state.history
    previous_state = history.deleted[0] if history.deleted else target.state
    if previous_state in _FINAL_EXECUTION_STATES:
        raise ValueError("final Execution records are immutable")


@event.listens_for(Execution, "before_delete")
def _prevent_execution_delete(_mapper: object, _connection: object, _target: Execution) -> None:
    """Reject deletion; a future explicit retention workflow owns this operation."""
    raise ValueError("Execution history cannot be deleted by the runtime")


class ScheduleConcurrencyLock(Base):
    """Fenced lease protecting one Schedule from overlapping Task execution."""

    __tablename__ = "schedule_concurrency_locks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["schedule_id"],
            ["schedules.schedule_id"],
            name="fk_schedule_concurrency_locks_schedule",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["task_id"],
            ["tasks.task_id"],
            name="fk_schedule_concurrency_locks_task",
            ondelete="RESTRICT",
        ),
        CheckConstraint("fencing_token >= 1", name="ck_schedule_concurrency_fencing_token"),
        Index("ix_schedule_concurrency_locks_expires_at", "expires_at"),
    )

    schedule_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(36), nullable=False)
    lease_token: Mapped[str] = mapped_column(String(36), nullable=False)
    fencing_token: Mapped[int] = mapped_column(Integer, nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class Schedule(Base):
    """Persistent timing definition that can produce future Task submissions."""

    __tablename__ = "schedules"
    __table_args__ = (
        CheckConstraint(
            "schedule_kind IN ('interval', 'cron', 'one_time')",
            name="ck_schedules_kind",
        ),
        CheckConstraint(
            "status IN ('active', 'suspended', 'completed', 'archived')",
            name="ck_schedules_status",
        ),
        CheckConstraint("length(name) <= 100", name="ck_schedules_name_length"),
        CheckConstraint("task_type_version >= 1", name="ck_schedules_task_type_version"),
        CheckConstraint("length(timezone) BETWEEN 1 AND 100", name="ck_schedules_timezone_length"),
        ForeignKeyConstraint(
            ["agent_id"], ["agents.agent_id"], name="fk_schedules_agent", ondelete="RESTRICT"
        ),
        Index("ix_schedules_agent_status", "agent_id", "status"),
        Index("ix_schedules_status_kind", "status", "schedule_kind"),
    )

    schedule_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(36), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    task_type: Mapped[str] = mapped_column(String(200), nullable=False)
    task_type_version: Mapped[int] = mapped_column(Integer, nullable=False)
    input_document: Mapped[Any] = mapped_column(JSON, nullable=False)
    schedule_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    trigger_document: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    timezone: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class ModelProvider(Base):
    """Non-secret metadata for a configured OpenAI-compatible model provider."""

    __tablename__ = "model_providers"
    __table_args__ = (
        CheckConstraint("length(name) BETWEEN 1 AND 64", name="ck_model_providers_name_length"),
        CheckConstraint(
            "length(base_url) BETWEEN 1 AND 500",
            name="ck_model_providers_base_url_length",
        ),
        CheckConstraint(
            "length(model) BETWEEN 1 AND 200",
            name="ck_model_providers_model_length",
        ),
        CheckConstraint(
            "length(secret_ref_name) BETWEEN 1 AND 128",
            name="ck_model_providers_secret_ref_length",
        ),
    )

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    is_local: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    secret_ref_name: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class Workspace(Base):
    """Approved local project directory that file tools are strictly confined to."""

    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint("length(name) BETWEEN 1 AND 64", name="ck_workspaces_name_length"),
        CheckConstraint(
            "length(root_path) BETWEEN 1 AND 500",
            name="ck_workspaces_root_path_length",
        ),
        UniqueConstraint("name", name="uq_workspaces_name"),
    )

    workspace_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    root_path: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
