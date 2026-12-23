"""Add stable Task idempotency keys and payload fingerprints.

Revision ID: 0005_task_idempotency
Revises: 0004_schedule_definitions
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_task_idempotency"
down_revision = "0004_schedule_definitions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("idempotency_key", sa.String(length=200), nullable=True))
    op.add_column(
        "tasks",
        sa.Column("idempotency_payload_hash", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "uq_tasks_idempotency_key",
        "tasks",
        ["idempotency_key"],
        unique=True,
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_tasks_idempotency_key", table_name="tasks")
    op.drop_column("tasks", "idempotency_payload_hash")
    op.drop_column("tasks", "idempotency_key")
