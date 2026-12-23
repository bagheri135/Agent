"""Persist per-Schedule recovery cursors.

Revision ID: 0007_schedule_recovery_cursors
Revises: 0006_schedule_concurrency
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_schedule_recovery_cursors"
down_revision = "0006_schedule_concurrency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schedule_recovery_cursors",
        sa.Column("schedule_id", sa.String(length=36), nullable=False),
        sa.Column("last_dispatched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["schedule_id"],
            ["schedules.schedule_id"],
            name="fk_schedule_recovery_cursors_schedule",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("schedule_id"),
    )


def downgrade() -> None:
    op.drop_table("schedule_recovery_cursors")
