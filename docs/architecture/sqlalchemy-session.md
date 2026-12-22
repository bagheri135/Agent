# SQLAlchemy Engine and Session Layer

**Status:** Implemented for p3-sqlalchemy and p3-registry; PostgreSQL 16 session and persistence compatibility is covered by p3-postgres.  
**Scope:** Engine construction, configuration, Session factory, transaction boundary, rollback, resource cleanup, and SQLite foreign-key enforcement.

## Configuration

The application uses `AGENT_DATABASE_URL` via the existing Pydantic Settings environment configuration. The default is local SQLite (`sqlite:///./agent.db`) to preserve local-first startup without requiring a separate database service. Override it through the environment for another SQLAlchemy-supported database. Do not commit credentials or production connection strings.

`AGENT_DATABASE_ECHO` controls SQL statement logging and defaults to false. SQLAlchemy engine parameter values are hidden in logs (`hide_parameters=True`). SQLite connections enable `check_same_thread=False` for use across application threads; other dialects receive no SQLite-specific options. `pool_pre_ping=True` checks pooled connections before reuse. SQLite connections enable PRAGMA foreign_keys=ON at connection creation; this is required for the Registry's deferred one-to-one Agent/configuration constraints.

## API

- `Database(database_url, echo=False)`: explicit construction suitable for tests and dependency injection.
- `Database.from_settings()`: construct from validated application settings.
- `Database.session_factory`: SQLAlchemy `sessionmaker`, configured with `autoflush=False` and `expire_on_commit=False`.
- `Database.session_scope()`: context-managed unit of work. Commits only after the caller returns normally; rolls back on any exception and re-raises it; closes the Session in all cases.
- `Database.dispose()`: disposes the Engine connection pool.
- `get_database()`: cached process-level instance; tests or callers that change settings should clear the cache or instantiate `Database` directly.

## Guarantees and limitations

- A Session is short-lived and not intended for concurrent sharing between threads/tasks.
- The context manager owns transaction completion. Callers must not suppress errors inside the scope if they expect rollback.
- Engine creation does not create domain tables or run migrations. Schema creation and migration policy belong to Alembic.
- This layer does not define ORM entities, repositories, API endpoints, credentials storage, or database backup/recovery.
- SQLite remains the development/default local backend. PostgreSQL 16 connection, transaction, and Registry behavior is exercised by p3-postgres; see [postgresql.md](postgresql.md).
