"""Establish the initial migration baseline without domain tables.

Revision ID: 0001_initial_schema_baseline
Revises:
Create Date: 2026-12-22
"""


revision: str = "0001_initial_schema_baseline"
down_revision: str | tuple[str, ...] | None = None
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    """Create the Alembic version marker; domain schema is not implemented yet."""
    pass


def downgrade() -> None:
    """Return to the pre-migration baseline."""
    pass
