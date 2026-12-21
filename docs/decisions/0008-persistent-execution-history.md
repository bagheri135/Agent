# ADR 0008: Persistent Execution History

- Status: Accepted (storage design deferred)
- Date: 2026-12-20

## Context

Scheduled and autonomous work must be explainable after the fact: what ran, when, with what
result, and why it failed. In-memory history disappears on restart and blocks recovery,
audit, and duplicate prevention.

## Decision

Execution history is persistent by default. Each Execution attempt is stored with its task
reference, attempt number, worker reference, timestamps, final state, and result or error
summary. Final outcomes are append-only and are not rewritten. Execution history is retained
under `docs/architecture/data-retention-and-recovery.md` and is included in backups.

## Alternatives considered

- Keep history only in memory or logs.
- Store only the latest status on the task.

## Rationale

Persistent attempts make retries, failure analysis, audit, and post-restore integrity checks
possible. Logs alone are not structured and can be rotated away.

## Deferred technical selections

- Schema and table design.
- SQLAlchemy 2.x and Alembic configuration details.
- Storage layout for large results and artifacts.
- PostgreSQL scaling details.

These belong to the persistence phase. SQLite first with PostgreSQL later is recorded in
ADR 0001.

## Consequences

- History grows over time and needs retention and archival policy.
- Database backup and restore must include history consistently.

## Risks

- Storage growth. Mitigation: retention and archival rules, never automatic deletion of
  history without a valid backup.
- Sensitive data in history. Mitigation: redaction and secret-reference rules.

## Future implications

Every feature that runs work must write execution history through one persistence path. The
audit, monitoring, and recovery features build on it.
