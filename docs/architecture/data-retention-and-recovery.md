# Data Retention, Portability, and Complete Recovery

This document defines the architectural requirements for keeping data, retaining history,
backing up the environment, and restoring it completely on a new machine.

This is a requirement document. Phase 0 does not implement backup, export, migration, or
restore features. Nothing described here exists in the code today. The requirements bind the
phases that implement storage, backup, and recovery.

## Goal

A user must be able to move Agent to another machine, or recover after a failure, without
repeating completed development, setup, or configuration work. This includes moving between
Windows and Ubuntu in either direction, for all features that are platform-supported.

## Data categories

| Category | Examples | Default treatment |
| --- | --- | --- |
| Agent definitions and configurations | Identity, mode, settings, capability selection | Preserve; back up |
| Agent permissions | Grants, scopes, temporary grants | Preserve; back up; audit changes |
| Task definitions | Input, type, priority, retry policy, status | Preserve; back up |
| Schedules | Rules, timezone, active or suspended state | Preserve; back up |
| Execution history | Attempts, timings, states, worker references | Preserve; back up; append-only |
| Execution results | Result payloads and artifact references | Preserve; back up; large artifacts may be archived |
| Event records | Domain state-change Events, notification Events, correlation and causation metadata | Domain state-change Events preserved with history and backed up; notification and non-authoritative Events use configurable retention; no secrets |
| Audit records | Permission changes, approvals, denials, sensitive actions | Preserve; append-only; never deleted automatically |
| Application configuration | Non-secret settings, `.env.example` values | Preserve; back up |
| Plugin manifests and versions | Identity, version, declared permissions, dependencies | Preserve; back up |
| Installed plugin references | Origin, version, content hash, enabled state | Preserve; back up metadata; reinstall files on restore |
| Database schema and migration history | Schema version, applied migrations | Preserve; required for compatible restore |
| Project architecture decisions | `docs/decisions/` | Preserve in Git; included in full backup |
| PROJECT_STATE.md | Authoritative state record | Preserve in Git; included in full backup |
| Logs and diagnostic information | Application logs, worker logs, error traces | Archive with configurable retention; redact sensitive data |
| Secret references | Names and locations of secrets, never values | Preserve references; values handled separately (see below) |

## Retention policy

### Must be preserved

- Agent definitions, permissions, tasks, schedules, plugin metadata, schema and migration
  history, audit records, and project architecture documents are kept without automatic
  expiration.
- Execution history and results are retained by default. They are only archived or cleaned
  under an explicit retention policy.

### May be archived

- Large execution results and artifacts may move to an archive after an explicit policy is
  configured. The history record stays; the payload becomes an archive reference.
- Logs may be rolled over and archived on a configured schedule.

### Configurable log retention

- Log retention period and size limits are configuration values, not hard-coded constants.
- Changing retention settings is recorded as a configuration change in audit history.
- This document sets no default number of days; the default is documented when logging is
  implemented.

### Deletion

- Deletion of history is an explicit, user-approved operation. It is never automatic.
- A request to delete a record first checks that a valid, recent backup exists that covers
  the deletion point. If no valid backup exists, deletion is blocked with a clear message.
- Deletion is recorded in audit history (what was deleted, when, by whom, why).
- Audit records and permission history are never deleted automatically.

### Event and message retention

- Event records that report domain state changes are preserved with Execution and Task
  history and are included in backups. Notification Events and other non-authoritative
  Events may follow a configurable retention policy defined by the implementing phase.
- Event payloads and Event metadata, and Message payloads, follow the same no-secret rule
  as logs, results, and audit details. Message has no metadata field in this contract.
  Messages are retained only where a later phase defines storage and trace retention for
  them. Validation and retention of `causation_id` references depend on the future
  transport and storage design.
- Event records are append-only after acceptance. Deleting an Event requires the same
  explicit, user-approved process and valid-backup check as other history deletion, and is
  recorded in audit history. Deleting Event records never deletes owning entity history.

### Preventing sensitive data in logs

- Secrets, tokens, passwords, and raw credential values must never enter logs, error
  messages, task results, Event payloads and Event metadata, Message payloads, or audit
  details.
- Agents and plugins receive secret references; resolution happens at the point of use.
- A redaction layer filters known secret values and common credential patterns before log
  storage.
- Audit records store secret names and actions, not secret values.
- Tests must include a check that sample secrets do not appear in logs.

### Consistency with backup and recovery

- History is append-only for final outcomes, so a restored backup has a consistent point in
  time.
- Backups capture the database and related metadata at one consistent moment (a snapshot),
  so records do not reference missing data.
- After restore, history continuity is checked: sequence gaps, references to missing records,
  and schema version are verified before the system reports ready.

## Backup architecture

A backup is complete only if it contains all items below and passes integrity verification.

### Required backup scope

1. Database snapshot (agents, permissions, tasks, schedules, executions, history, audit
   records, plugin metadata) at a consistent point in time.
2. Agent configurations and non-secret application configuration.
3. Schedules and their state.
4. Plugin metadata: manifests, versions, declared permissions, dependencies, content hashes.
5. Version information: Agent version, extension-contract version, schema and migration
   version.
6. Configuration files and `.env.example`.
7. Migration history.
8. Execution history and results according to the retention policy (archive references
   included; archived artifacts handled as a separate declared part of the backup).
9. Documentation, architecture decisions, and `PROJECT_STATE.md` in full backups. (They are
   also portable through Git.)
10. Secret references only, never secret values.

### Secrets

- Plaintext backup files must never contain secret values.
- Secret export is a separate, explicit operation with its own encryption (for example,
  passphrase-derived encryption or an OS key store export) and a separate file.
- A restore without the secret export restores all non-secret data and reports exactly which
  secret references need values from the user.
- Encryption details are a deferred technical selection; no format is chosen here.

### Backup completeness proof

Each backup includes a manifest that lists every part, its size, and its checksum, plus the
schema version and Agent version. A backup is valid only if all listed parts exist and all
checksums match. A backup without a valid manifest or with a checksum mismatch is reported as
incomplete and is not accepted as a restore source.

## Recovery architecture

### Complete restoration on a new machine

1. Install Python 3.12 and uv on the new machine (or restore the locked environment with uv).
2. Clone the repository at the recorded commit, or restore the documentation part from the
   backup.
3. Restore dependencies from `uv.lock` to get the exact versions.
4. Verify the backup manifest and checksums before touching data.
5. Check backup version compatibility with the installed Agent version.
6. Restore the database snapshot and apply any declared forward migrations allowed by the
   compatibility policy.
7. Restore non-secret configuration and secret references. Ask the user for secret values
   through the encrypted secret export or manual entry.
8. Reinstall plugin versions from recorded references, or from the recorded origin, and
   verify content hashes and contract compatibility.
9. Run post-restore health checks and integrity verification.
10. Record the recovery event in audit history.

### Windows-to-Ubuntu and Ubuntu-to-Windows migration

- Stored data uses portable formats and UTC timestamps, not platform-specific paths or
  encodings.
- File paths are stored relative to workspace roots or converted through an explicit mapping;
  absolute paths are never authoritative data.
- Line endings of text artifacts follow `.gitattributes` (LF).
- Any feature that depends on an OS capability must declare which platforms support it and
  fail clearly on unsupported platforms.
- Migration in both directions uses the same steps above. A restore on a different OS family
  is a supported case, not an exception.

### Environment reconstruction

- Python version comes from `.python-version`.
- Dependency versions come from `uv.lock`.
- Configuration comes from the backup and `.env.example`.
- The restore procedure produces the same runnable state on the new machine without manual
  re-creation of agents, tasks, or schedules.

### Post-restore health checks and verification

- Schema version matches the expected version (or migrations applied cleanly).
- Row counts and checksum of critical tables match values recorded in the backup manifest.
- No task is left in `running` state with a live-looking worker after restore; stale leases
  are expired and recovered under worker recovery rules.
- Every referenced execution, schedule, agent, and plugin record exists.
- Plugin compatibility check passes or reports a clear blocking list.
- Health endpoint responds with status ok, and the restore report is written.

### Proof of successful restoration

A restore is successful only when:

1. All manifest checksums passed before restore.
2. All declared post-restore integrity checks passed.
3. The health check passes.
4. A restore report records backup identity, manifest checksum, Agent version, schema
   version, verification results, and the date.
5. A test restore of a sample backup on a clean environment passes as part of acceptance for
   the phase that implements backups.

## Deferred technical selections

Not decided in Phase 0:

- Backup archive format and compression.
- Secret encryption format.
- Artifact archive storage layout.
- Database engine details (SQLite first, PostgreSQL later) and their snapshot methods.

## Related documents

- [PROJECT_STATE.md](../../PROJECT_STATE.md)
- [ADR 0008: Persistent Execution History](../decisions/0008-persistent-execution-history.md)
- [ADR 0009: Local-First Operation](../decisions/0009-local-first-operation.md)
- [ADR 0010: Portability and Complete Recovery](../decisions/0010-portability-and-complete-recovery.md)
