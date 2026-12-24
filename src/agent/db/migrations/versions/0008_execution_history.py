"""Persist immutable per-attempt Execution outcomes and timing.

Revision ID: 0008_execution_history
Revises: 0007_schedule_recovery_cursors
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_execution_history"
down_revision = "0007_schedule_recovery_cursors"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "executions",
        sa.Column("execution_id", sa.String(length=36), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("worker_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("result_document", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("error_document", sa.JSON(none_as_null=True), nullable=True),
        sa.Column(
            "cancellation_requested_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("cancellation_requested_by", sa.String(length=200), nullable=True),
        sa.CheckConstraint("attempt_number >= 1", name="ck_executions_attempt_number"),
        sa.CheckConstraint(
            "state IN ('running', 'succeeded', 'failed', 'cancelled')",
            name="ck_executions_state",
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_executions_duration_ms",
        ),
        sa.CheckConstraint(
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
        sa.CheckConstraint(
            "finished_at IS NULL OR started_at <= finished_at",
            name="ck_executions_time_order",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.task_id"],
            name="fk_executions_task",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("execution_id"),
        sa.UniqueConstraint(
            "task_id", "attempt_number", name="uq_executions_task_attempt"
        ),
    )
    op.create_index(
        "uq_executions_active_task",
        "executions",
        ["task_id"],
        unique=True,
        sqlite_where=sa.text("state = 'running'"),
        postgresql_where=sa.text("state = 'running'"),
    )
    op.create_index(
        "ix_executions_task_created_at",
        "executions",
        ["task_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_executions_task_created_at", table_name="executions")
    op.drop_index("uq_executions_active_task", table_name="executions")
    op.drop_table("executions")
