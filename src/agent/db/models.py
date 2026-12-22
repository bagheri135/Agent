"""SQLAlchemy mappings for the persistent Agent Registry."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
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
