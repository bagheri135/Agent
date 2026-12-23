"""Add persistent Schedule definitions for interval, cron, and one-time triggers.

Revision ID: 0004_schedule_definitions
Revises: 0003_durable_task_queue
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0004_schedule_definitions"
down_revision: str | tuple[str, ...] | None = "0003_durable_task_queue"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    """Create durable schedule definitions without occurrence or execution semantics."""
    op.create_table(
        "schedules",
        sa.Column("schedule_id", sa.String(length=36), primary_key=True),
        sa.Column("agent_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("task_type", sa.String(length=200), nullable=False),
        sa.Column("task_type_version", sa.Integer(), nullable=False),
        sa.Column("input_document", sa.JSON(), nullable=False),
        sa.Column("schedule_kind", sa.String(length=16), nullable=False),
        sa.Column("trigger_document", sa.JSON(), nullable=False),
        sa.Column("timezone", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "schedule_kind IN ('interval', 'cron', 'one_time')",
            name="ck_schedules_kind",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'suspended', 'completed', 'archived')",
            name="ck_schedules_status",
        ),
        sa.CheckConstraint("length(name) <= 100", name="ck_schedules_name_length"),
        sa.CheckConstraint("task_type_version >= 1", name="ck_schedules_task_type_version"),
        sa.CheckConstraint(
            "length(timezone) BETWEEN 1 AND 100",
            name="ck_schedules_timezone_length",
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.agent_id"],
            name="fk_schedules_agent",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_schedules_agent_status", "schedules", ["agent_id", "status"])
    op.create_index("ix_schedules_status_kind", "schedules", ["status", "schedule_kind"])


def downgrade() -> None:
    """Remove only Schedule definitions introduced by this revision."""
    op.drop_index("ix_schedules_status_kind", table_name="schedules")
    op.drop_index("ix_schedules_agent_status", table_name="schedules")
    op.drop_table("schedules")
