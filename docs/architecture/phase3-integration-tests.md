# Phase 3 Database, Migration, and Registry Integration Tests

**Status:** Implemented in the `p3-tests` pull request; exact-head validation and merge are pending.  
**Roadmap scope:** `p3-tests` only — integration tests for the database, Alembic migrations, and Agent Registry.

## Test environment

The integration suite uses temporary, on-disk SQLite database files created under pytest's
`tmp_path`. It applies the repository's real Alembic migration chain and then exercises the
SQLAlchemy `Database`, Registry, configuration service, and lifecycle service against the
same persisted database. It does not substitute mocks for database, migration, or service
behavior.

## Coverage

Run the focused suite with:

```bash
uv run pytest tests/test_phase3_integration.py -q
```

The suite contains two end-to-end tests:

1. **Migration lifecycle**
   - Upgrade a new database file to Alembic `head`.
   - Verify the version row and the exact expected tables: `alembic_version`, `agents`,
     and `agent_configs`.
   - Downgrade to `base` and verify the domain tables and revision row are removed.
   - Upgrade the same temporary database file to `head` again and verify the schema and
     revision are restored.
   - Downgrade is intentionally exercised only against a disposable empty test database;
     it is not an instruction to downgrade a user database containing data.

2. **Registry, configuration, and lifecycle workflow**
   - Register multiple Agents and verify retrieval, listing, and mutable metadata updates.
   - Update one Agent's configuration, reject an invalid document, and verify configuration
     revisions and payloads remain independent between Agents.
   - Exercise Enable, Disable, Stop, and Archive against the persisted records.
   - Verify cancellation semantics for Disable versus Stop.
   - Reject invalid/repeated transitions, including Archive while enabled and operations
     against an archived Agent.
   - Verify archived records are hidden by default, remain available when requested, and
     reject metadata/configuration mutation.

The focused suite is also included in the normal full test run:

```bash
uv run pytest
```

## Boundaries

- These tests establish the Phase 3 SQLite integration contract only.
- They do not claim PostgreSQL compatibility; that remains the separate `p3-postgres`
  roadmap task.
- They do not add Task, Schedule, Execution, Worker, Scheduler, API, authorization, or
  runtime behavior.
- No migration or production schema change is introduced by this test task.
- The default local-first setup continues to require no external database service.
