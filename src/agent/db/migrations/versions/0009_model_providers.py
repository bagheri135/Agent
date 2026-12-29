"""Persist non-secret metadata for OpenAI-compatible model providers.

Revision ID: 0009_model_providers
Revises: 0008_execution_history
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0009_model_providers"
down_revision = "0008_execution_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_providers",
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("is_local", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("secret_ref_name", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 64", name="ck_model_providers_name_length"),
        sa.CheckConstraint(
            "length(base_url) BETWEEN 1 AND 500",
            name="ck_model_providers_base_url_length",
        ),
        sa.CheckConstraint(
            "length(model) BETWEEN 1 AND 200",
            name="ck_model_providers_model_length",
        ),
        sa.CheckConstraint(
            "length(secret_ref_name) BETWEEN 1 AND 128",
            name="ck_model_providers_secret_ref_length",
        ),
        sa.PrimaryKeyConstraint("name"),
    )


def downgrade() -> None:
    op.drop_table("model_providers")
