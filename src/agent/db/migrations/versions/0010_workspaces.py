"""Persist approved local workspace roots for Phase 02 file tools.

Revision ID: 0010_workspaces
Revises: 0009_model_providers
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0010_workspaces"
down_revision = "0009_model_providers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workspaces",
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("root_path", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 64", name="ck_workspaces_name_length"),
        sa.CheckConstraint(
            "length(root_path) BETWEEN 1 AND 500",
            name="ck_workspaces_root_path_length",
        ),
        sa.PrimaryKeyConstraint("workspace_id"),
        sa.UniqueConstraint("name", name="uq_workspaces_name"),
    )


def downgrade() -> None:
    op.drop_table("workspaces")
