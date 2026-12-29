"""Shared FastAPI dependencies for the Management API."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from agent.api.errors import ApiError
from agent.db.session import Database, get_database
from agent.secrets import SecretStore, SecretStoreUnavailableError, create_secret_store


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


def get_secret_store(request: Request) -> SecretStore:
    """Return the app-scoped SecretStore or construct the approved OS credential store."""
    configured = getattr(request.app.state, "secret_store", None)
    if isinstance(configured, SecretStore):
        return configured
    try:
        store = create_secret_store()
    except SecretStoreUnavailableError:
        raise ApiError(
            status_code=503,
            code="secret_store_unavailable",
            message="OS credential store is unavailable.",
        ) from None
    request.app.state.secret_store = store
    return store
