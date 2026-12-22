# Alembic Migration Infrastructure

**Status:** Implemented for roadmap task `p3-alembic`; final exact-commit validation pending.  
**Scope:** Versioned migration tooling, configuration, environment, and a root baseline revision. Domain tables and ORM metadata are not implemented by this task.

## Configuration and runtime

- Alembic is a runtime dependency, locked in `uv.lock`.
- Configuration lives at repository-root `alembic.ini`; migration scripts are under `src/agent/db/migrations/versions`.
- The Alembic environment reads the validated `AGENT_DATABASE_URL` setting from the existing Pydantic Settings object. The ini URL is only a fallback for CLI tooling; runtime configuration is authoritative.
- Online migrations use a short-lived SQLAlchemy connection with `NullPool`; offline mode emits SQL without opening a DBAPI connection. URL precedence is an explicit programmatic override, then a non-default Agent settings URL (including `AGENT_DATABASE_URL`/`.env`), then the URL in `alembic.ini`. Explicit overrides are resolved before settings validation.
- `target_metadata` is intentionally `None`: no domain ORM metadata exists yet. Autogeneration is not currently a supported workflow.

## Current baseline

Revision `0001_initial_schema_baseline` establishes a versioned migration chain without creating domain tables. Alembic creates and maintains its own `alembic_version` marker. This baseline is deliberately empty; it must not be mistaken for implementation of the proposed Phase 3 schema.

Future schema changes must be authored as new revisions after their ORM/schema scope is approved. Do not edit an already applied revision to change database state.

## Commands

From the repository root:

```bash
uv run alembic upgrade head
uv run alembic current
uv run alembic history
uv run alembic downgrade base
```

Set `AGENT_DATABASE_URL` before running the commands to target a non-default database. Never put credentials or production URLs in committed configuration.\n\nMigration execution must be serialized operationally: run migrations from one deployment/maintenance process at a time per database. The project does not yet implement a cross-database migration lock; `NullPool` controls connection pooling, not concurrent migration runners.

## Boundaries

- No domain ORM entities, tables, schema autogeneration, Registry, CRUD, Agent persistence, or lifecycle operations.
- No PostgreSQL compatibility claim; that belongs to the separate `p3-postgres` task.
- The baseline and SQLite migration smoke tests prove the versioned migration mechanism only, not the proposed schema's implementation or data recovery.
