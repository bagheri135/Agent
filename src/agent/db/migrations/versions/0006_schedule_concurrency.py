"""Add fenced Schedule concurrency leases.

Revision ID: 0006_schedule_concurrency
Revises: 0005_task_idempotency
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_schedule_concurrency"
down_revision = "0005_task_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schedule_concurrency_locks",
        sa.Column("schedule_id", sa.String(length=36), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column("lease_token", sa.String(length=36), nullable=False),
        sa.Column("fencing_token", sa.Integer(), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "fencing_token >= 1", name="ck_schedule_concurrency_fencing_token"
        ),
        sa.ForeignKeyConstraint(
            ["schedule_id"],
            ["schedules.schedule_id"],
            name="fk_schedule_concurrency_locks_schedule",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.task_id"],
            name="fk_schedule_concurrency_locks_task",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("schedule_id"),
    )
    op.create_index(
        "ix_schedule_concurrency_locks_expires_at",
        "schedule_concurrency_locks",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_schedule_concurrency_locks_expires_at", table_name="schedule_concurrency_locks"
    )
    op.drop_table("schedule_concurrency_locks")
