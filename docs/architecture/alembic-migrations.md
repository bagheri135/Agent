# Alembic Migration Infrastructure

**Status:** Implemented for p3-alembic, p3-registry, and p5-results; PostgreSQL 16 migration compatibility is exercised by CI.  
**Scope:** Versioned migration tooling and the linear schema history. The root baseline remains empty; domain tables are introduced only by forward migrations.

## Configuration and runtime

- Alembic is a runtime dependency, locked in `uv.lock`.
- Configuration lives at repository-root `alembic.ini`; migration scripts are under `src/agent/db/migrations/versions`.
- The Alembic environment reads the validated `AGENT_DATABASE_URL` setting from the existing Pydantic Settings object. The ini URL is only a fallback for CLI tooling; runtime configuration is authoritative.
- Online migrations use a short-lived SQLAlchemy connection with `NullPool`; offline mode emits SQL without opening a DBAPI connection. URL precedence is an explicit programmatic override, then a non-default Agent settings URL (including `AGENT_DATABASE_URL`/`.env`), then the URL in `alembic.ini`. Explicit overrides are resolved before settings validation.
- `target_metadata` is intentionally `None`: no domain ORM metadata exists yet. Autogeneration is not currently a supported workflow.

## Current baseline

Revision 0001_initial_schema_baseline remains immutable and deliberately empty. Revision 0002_agent_registry creates agents and agent_configs. Revisions 0003 through 0007 add the durable Task queue, Schedules, idempotency, Schedule concurrency, and Schedule recovery cursors. Revision 0008_execution_history adds the append-only per-attempt `executions` table, including unique Task/attempt identity, a one-active-attempt partial unique index, result/error outcome constraints, and UTC timing fields. The migration chain is exercised on SQLite and PostgreSQL 16 by the dedicated compatibility test.

Future schema changes must be authored as new revisions. Never edit an already applied revision to change database state.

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

- No schema autogeneration, durable Worker registry/leases, Plugin, Event, or Message persistence. Task, Schedule, and Execution persistence is implemented only to the extent recorded by their accepted roadmap tasks.
- PostgreSQL 16 migration compatibility is covered by [postgresql.md](postgresql.md); this does not establish a production migration lock or deployment procedure.
- The baseline and SQLite migration smoke tests prove the versioned migration mechanism only, not the proposed schema's implementation or data recovery.
