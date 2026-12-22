"""Create the Agent Registry and mandatory one-to-one default configuration.

Revision ID: 0002_agent_registry
Revises: 0001_initial_schema_baseline
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0002_agent_registry"
down_revision: str | tuple[str, ...] | None = "0001_initial_schema_baseline"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def _create_agents(include_config_fk: bool) -> None:
    constraints = [
        sa.CheckConstraint(
            "status IN ('disabled', 'enabled', 'archived')",
            name="ck_agents_status",
        ),
        sa.CheckConstraint(
            "(status = 'archived' AND archived_at IS NOT NULL) "
            "OR (status != 'archived' AND archived_at IS NULL)",
            name="ck_agents_archived_at",
        ),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 100", name="ck_agents_name_length"),
        sa.CheckConstraint(
            "length(description) <= 1000",
            name="ck_agents_description_length",
        ),
        sa.CheckConstraint("agent_id = config_id", name="ck_agents_config_identity"),
        sa.UniqueConstraint("config_id", name="uq_agents_config_id"),
    ]
    if include_config_fk:
        constraints.append(
            sa.ForeignKeyConstraint(
                ["config_id"],
                ["agent_configs.agent_id"],
                name="fk_agents_config",
                deferrable=True,
                initially="DEFERRED",
            )
        )

    op.create_table(
        "agents",
        sa.Column("agent_id", sa.String(length=36), primary_key=True),
        sa.Column("config_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("name_key", sa.String(length=512), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        *constraints,
    )


def _create_agent_configs() -> None:
    op.create_table(
        "agent_configs",
        sa.Column("agent_id", sa.String(length=36), primary_key=True),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("config_document", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("schema_version = 1", name="ck_agent_configs_schema_version"),
        sa.CheckConstraint("revision >= 1", name="ck_agent_configs_revision"),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.agent_id"],
            name="fk_agent_configs_agent",
            deferrable=True,
            initially="DEFERRED",
        ),
    )


def upgrade() -> None:
    """Create both sides of the deferred one-to-one relationship."""
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        # SQLite permits a forward FK reference in CREATE TABLE. Both sides
        # are deferred, so registration can insert both rows in one transaction.
        _create_agent_configs()
        _create_agents(include_config_fk=True)
    else:
        # PostgreSQL requires the referenced table to exist before the FK is
        # declared. Add the second deferred FK after both tables exist.
        _create_agents(include_config_fk=False)
        _create_agent_configs()
        op.create_foreign_key(
            "fk_agents_config",
            "agents",
            "agent_configs",
            ["config_id"],
            ["agent_id"],
            deferrable=True,
            initially="DEFERRED",
        )

    op.create_index(
        "uq_agents_active_name_key",
        "agents",
        ["name_key"],
        unique=True,
        sqlite_where=sa.text("status != 'archived'"),
        postgresql_where=sa.text("status != 'archived'"),
    )


def downgrade() -> None:
    """Remove Registry tables while preserving the migration baseline."""
    bind = op.get_bind()
    op.drop_index("uq_agents_active_name_key", table_name="agents")

    if bind.dialect.name == "sqlite":
        # The two deferred FKs form a cycle. Empty both tables before dropping
        # them; defer_foreign_keys applies until the migration transaction ends.
        bind.exec_driver_sql("PRAGMA defer_foreign_keys=ON")
        op.execute(sa.text("DELETE FROM agents"))
        op.execute(sa.text("DELETE FROM agent_configs"))
        op.drop_table("agents")
        op.drop_table("agent_configs")
    else:
        # PostgreSQL queues deferred FK trigger events for row-level DELETEs.
        # DDL cannot alter a table while those events are pending in this
        # migration transaction. Dropping the tables already removes their
        # rows, so avoid DELETE and drop the cyclic FK before its target table.
        op.drop_constraint("fk_agents_config", "agents", type_="foreignkey")
        op.drop_table("agent_configs")
        op.drop_table("agents")
