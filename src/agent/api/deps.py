"""Shared FastAPI dependencies for the Management API."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from agent.db.session import Database, get_database


def get_db(request: Request) -> Database:
    """Return the app-scoped Database, falling back to the global configured instance."""
    configured = getattr(request.app.state, "database", None)
    if isinstance(configured, Database):
        return configured
    return get_database()


def get_session(request: Request) -> Iterator[Session]:
    """Provide one transaction-scoped SQLAlchemy Session per request."""
    database = get_db(request)
    with database.session_scope() as session:
        yield session
