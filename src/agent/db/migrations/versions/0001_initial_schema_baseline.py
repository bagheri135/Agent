"""Establish the initial migration baseline without domain tables.

Revision ID: 0001_initial_schema_baseline
Revises:
Create Date: 2026-12-22
"""

from collections.abc import Sequence


revision: str = "0001_initial_schema_baseline"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the Alembic version marker; domain schema is not implemented yet."""
    pass


def downgrade() -> None:
    """Return to the pre-migration baseline."""
    pass
