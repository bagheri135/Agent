# PostgreSQL Compatibility and Test Path

**Status:** Accepted on main. PostgreSQL 16 compatibility is exercised by the dedicated integration test and CI service. SQLite remains the default local-first database.  
**Scope:** Roadmap task `p3-postgres` plus ongoing schema compatibility; this validates the current Registry, Task, Schedule, Execution migrations, configuration, and lifecycle path. It does not change the default database or configure production infrastructure.

## Test baseline

- PostgreSQL 16 is the CI compatibility baseline.
- SQLAlchemy uses the `postgresql+psycopg` dialect.
- The driver is test-only and pinned to `psycopg[binary]==3.2.9`; it is not an Agent runtime dependency.
- The application continues to default to `sqlite:///./agent.db`. PostgreSQL is selected only by explicit configuration.

## Local reproducible test

**Warning:** The test performs upgrade, downgrade-to-base, and re-upgrade. It refuses to run unless the database name is exactly `agent_test` and its `public` schema is empty. Use a disposable database only, never a development/shared/production database.

Start PostgreSQL 16:

```bash
docker run --rm --name agent-postgres-test -e POSTGRES_DB=agent_test -e POSTGRES_USER=agent -e POSTGRES_PASSWORD=agent -p 5432:5432 postgres:16
```

From the repository root:

```bash
uv sync --locked
uv pip install --python .venv/bin/python "psycopg[binary]==3.2.9"
export AGENT_TEST_POSTGRES_URL='postgresql+psycopg://agent:agent@localhost:5432/agent_test'
uv run pytest tests/test_postgres_compatibility.py -q
```

PowerShell:

```powershell
uv sync --locked
uv pip install --python .venv/bin/python "psycopg[binary]==3.2.9"
$env:AGENT_TEST_POSTGRES_URL = "postgresql+psycopg://agent:agent@localhost:5432/agent_test"
uv run pytest tests/test_postgres_compatibility.py -q
```

Without `AGENT_TEST_POSTGRES_URL`, the PostgreSQL test is skipped and the normal SQLite suite remains self-contained. GitHub Actions provisions a fresh PostgreSQL 16 service, installs the same pinned test driver, sets the dedicated URL, and runs the complete suite; CI therefore executes this test rather than skipping it.

If interrupted after migration begins, discard and recreate the disposable database before retrying.

## Verified compatibility surface

The PostgreSQL integration test covers the real Alembic chain through revision 0008, resulting schema including the `executions` table, deferred circular Agent/configuration foreign keys, partial unique indexes, Registry persistence and normalized uniqueness, timezone-aware timestamps, configuration revision updates, Enable/Stop/Archive lifecycle persistence, archived listing behavior, downgrade to base, and re-upgrade to head.

## Dialect notes

- SQLite-only connection arguments and `PRAGMA foreign_keys=ON` apply only to SQLite; PostgreSQL receives neither.
- PostgreSQL supports the migration's deferred circular foreign keys and partial unique index. The migration creates both tables before adding the reverse FK; SQLite uses forward-reference table creation.
- SQLAlchemy's portable `JSON` mapping uses PostgreSQL's native JSON storage; no PostgreSQL-specific JSON operators are required.
- Timestamp columns are timezone-aware. PostgreSQL returns aware timestamps; SQLite reads are normalized by the existing UTC type decorator.
- Alembic uses `NullPool` and disposes migration connections. This is not a cross-process migration lock; migrations must be serialized operationally.

## Boundaries

PostgreSQL 16 is the tested baseline, not a production-hosting recommendation or a promise for every PostgreSQL major version. This task adds no runtime dependency, credentials, production database, domain tables beyond the existing Registry, APIs, or runtime behavior.
