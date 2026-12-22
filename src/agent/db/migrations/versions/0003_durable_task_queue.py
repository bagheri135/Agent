"""Add durable Task storage and the transactional queue sequence allocator.

Revision ID: 0003_durable_task_queue
Revises: 0002_agent_registry
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0003_durable_task_queue"
down_revision: str | tuple[str, ...] | None = "0002_agent_registry"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    """Create the durable Task queue without Worker acquisition semantics."""
    op.create_table(
        "queue_counters",
        sa.Column("counter_id", sa.Integer(), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False),
        sa.CheckConstraint("counter_id = 1", name="ck_queue_counters_singleton"),
        sa.CheckConstraint("value >= 0", name="ck_queue_counters_value"),
    )
    op.execute(sa.text("INSERT INTO queue_counters (counter_id, value) VALUES (1, 0)"))
    op.create_table(
        "tasks",
        sa.Column("task_id", sa.String(36), primary_key=True),
        sa.Column("agent_id", sa.String(36), nullable=False),
        sa.Column("source_kind", sa.String(16), nullable=False),
        sa.Column("schedule_id", sa.String(36), nullable=True),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column("task_type", sa.String(200), nullable=False),
        sa.Column("task_type_version", sa.Integer(), nullable=False),
        sa.Column("input_document", sa.JSON(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("retry_policy", sa.JSON(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("attempts_used", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("queue_seq", sa.Integer(), nullable=True),
        sa.Column("output_document", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source_kind IN ('manual', 'schedule')", name="ck_tasks_source_kind"),
        sa.CheckConstraint(
            "(source_kind = 'manual' AND schedule_id IS NULL AND scheduled_for IS NULL) "
            "OR (source_kind = 'schedule' AND schedule_id IS NOT NULL "
            "AND scheduled_for IS NOT NULL)",
            name="ck_tasks_source_shape",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_tasks_status",
        ),
        sa.CheckConstraint("priority BETWEEN 1 AND 5", name="ck_tasks_priority"),
        sa.CheckConstraint("task_type_version >= 1", name="ck_tasks_type_version"),
        sa.CheckConstraint("timeout_seconds BETWEEN 1 AND 86400", name="ck_tasks_timeout"),
        sa.CheckConstraint("attempts_used >= 0", name="ck_tasks_attempts_used"),
        sa.CheckConstraint(
            "(status = 'queued' AND queue_seq IS NOT NULL) OR "
            "(status != 'queued' AND queue_seq IS NULL)",
            name="ck_tasks_queue_sequence_state",
        ),
        sa.CheckConstraint(
            "(status = 'succeeded' AND output_document IS NOT NULL) OR "
            "(status != 'succeeded' AND output_document IS NULL)",
            name="ck_tasks_output_state",
        ),
        sa.CheckConstraint(
            "next_attempt_at IS NULL OR status = 'queued'",
            name="ck_tasks_next_attempt_state",
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"], ["agents.agent_id"], name="fk_tasks_agent", ondelete="RESTRICT"
        ),
    )
    op.create_index(
        "uq_tasks_queued_queue_seq",
        "tasks",
        ["queue_seq"],
        unique=True,
        sqlite_where=sa.text("status = 'queued'"),
        postgresql_where=sa.text("status = 'queued'"),
    )
    op.create_index("ix_tasks_dispatch_order", "tasks", ["status", "priority", "queue_seq"])
    op.create_index("ix_tasks_agent_status", "tasks", ["agent_id", "status"])
    op.create_index("ix_tasks_created_at", "tasks", ["created_at"])


def downgrade() -> None:
    """Remove only the Task queue objects introduced by this revision."""
    op.drop_index("ix_tasks_created_at", table_name="tasks")
    op.drop_index("ix_tasks_agent_status", table_name="tasks")
    op.drop_index("ix_tasks_dispatch_order", table_name="tasks")
    op.drop_index("uq_tasks_queued_queue_seq", table_name="tasks")
    op.drop_table("tasks")
    op.drop_table("queue_counters")
