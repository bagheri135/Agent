# ADR 0010: Portability and Complete Environment Recovery

- Status: Accepted (backup format and tooling deferred)
- Date: 2026-12-20

## Context

Users invest time in agent definitions, schedules, plugins, and configuration. Moving to a
new machine, changing operating system, or recovering from failure must not force users to
repeat that work. The project must also stay portable as an open-source repository.

## Decision

Complete recovery is a mandatory architectural requirement. The system must eventually
back up all required data and configuration and restore a complete, verified environment on a
new machine, including Windows-to-Ubuntu and Ubuntu-to-Windows migration where supported.
Secrets are never stored as plaintext in backups; secret export is separate and encrypted.
Every backup carries a manifest with checksums, versions, and schema history. A restore is
complete only after post-restore integrity and health checks pass.

Detailed requirements are in `docs/architecture/data-retention-and-recovery.md`. Project
history, source, lock file, and architecture documents remain portable through Git.

## Alternatives considered

- Manual re-setup on a new machine.
- Backup only the database and leave configuration manual.

## Rationale

A partial backup creates silent data loss. Portability across operating systems matters
because local-first users may work on both Windows and Ubuntu.

## Deferred technical selections

- Archive format and compression.
- Encryption scheme for secret export.
- Artifact storage layout.
- Backup scheduling and tooling.

## Consequences

- Data storage must use portable formats, UTC timestamps, and relative paths.
- Every data-producing phase must record what it adds to the backup scope.
- Restore must be testable on a clean environment.

## Risks

- A backup that looks complete but misses a component. Mitigation: manifest, checksums, and
  test restores.
- Incompatible versions between backup and restore. Mitigation: version metadata and a
  compatibility policy.

## Future implications

Backup, migration, and recovery features are in the approved roadmap and are implemented in
later phases. Their acceptance criteria must include a successful test restore.
