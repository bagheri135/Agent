"""SQLAlchemy engine and unit-of-work session lifecycle."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from agent.core.config import get_settings


def _enable_sqlite_foreign_keys(connection: object, _record: object) -> None:
    """Enable SQLite FK enforcement for every pooled DBAPI connection."""
    cursor = connection.cursor()  # type: ignore[attr-defined]
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


class Database:
    """Own an Engine and provide short-lived, transaction-scoped Sessions."""

    def __init__(self, database_url: str, *, echo: bool = False) -> None:
        """Create a database engine and session factory for the supplied URL."""
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine: Engine = create_engine(
            database_url,
            echo=echo,
            hide_parameters=True,
            pool_pre_ping=True,
            connect_args=connect_args,
        )
        if self.engine.dialect.name == "sqlite":
            event.listen(self.engine, "connect", _enable_sqlite_foreign_keys)
        self.session_factory = sessionmaker(
            bind=self.engine,
            class_=Session,
            autoflush=False,
            expire_on_commit=False,
        )

    @classmethod
    def from_settings(cls) -> "Database":
        """Build a Database from application settings without embedding credentials."""
        settings = get_settings()
        return cls(settings.database_url, echo=settings.database_echo)

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """Yield one Session; commit on success, rollback on error, always close."""
        session = self.session_factory()
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        """Release pooled database connections and engine resources."""
        self.engine.dispose()


@lru_cache
def get_database() -> Database:
    """Return the process-wide configured Database instance."""
    return Database.from_settings()
