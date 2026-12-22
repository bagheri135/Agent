# Database Schema Design

**Status:** Proposed Phase 3 design; subject to technical-lead review before implementation.  
**Scope:** Logical relational schema and integrity requirements only. No ORM classes, migrations, repository code, API, or runtime behavior are defined here.

This document translates the approved domain contracts into a persistence proposal. It must be read with `domain-model.md`, `security-model.md`, and `data-retention-and-recovery.md`. Where those documents define a guarantee but not its storage mechanism, this schema records the requirement without claiming the mechanism is already implemented.

## 1. Design principles

- Use stable opaque UUID identifiers as primary keys for domain records; never use names or row positions as references.
- Store timestamps as timezone-aware UTC values. Persist lifecycle state and domain data separately from transient process state.
- Keep Agent configuration independent per Agent and version it using the approved `schema_version` and monotonic `revision` contract.
- Use foreign keys and database constraints for referential integrity where feasible; use transactions for multi-record invariants and lifecycle operations.
- Preserve final Task and Execution history. Archive is a lifecycle state, not automatic deletion.
- Never store raw credentials in metadata, configuration, Event/Message payloads, results, or logs. Persist secret references only where a later contract defines their format.
- Default-deny security rules remain application policy; database rows or Plugin declarations do not themselves grant permissions.
- Schema and migration version are recorded and recoverable. Exact migration mechanics belong to the implementation task.

## 2. Proposed tables

Logical types below are database-neutral. UUID, text, integer, boolean, JSON document, and UTC timestamp are illustrative logical types; the concrete SQLAlchemy and database mappings are Phase 3 implementation decisions.

### `agents`

One row per persistent Agent definition.

| Column | Logical type | Rules |
|---|---|---|
| `agent_id` | UUID | PK; required; immutable; never reused |
| `name` | text | Required; normalized uniqueness among non-archived Agents |
| `name_key` | text | Required; NFC + trimmed + case-folded comparison key; unique among non-archived Agents |
| `description` | text | Required; default empty; max 1000 characters; no secrets |
| `status` | text/enum | Required; `disabled`, `enabled`, or `archived` for stored rows; `created` is transient and must not be persisted |
| `created_at` | UTC timestamp | Required; immutable |
| `updated_at` | UTC timestamp | Required; monotonic; changes on accepted definition/config/status changes |
| `archived_at` | UTC timestamp | Nullable; present iff status is `archived`; immutable once set |

**Constraints and indexes:** PK on `agent_id`; check status domain; check archived timestamp/status consistency; partial or equivalent unique constraint on `name_key` for rows not archived. The exact cross-database implementation of conditional uniqueness is not selected here. Name validation and atomic conflict handling must match the domain contract.

### `agent_configs`

One current configuration document per Agent.

| Column | Logical type | Rules |
|---|---|---|
| `agent_id` | UUID | PK and FK to `agents.agent_id`; cascade deletion is not permitted |
| `schema_version` | integer | Required; currently supported value is 1 |
| `revision` | integer | Required; starts at 1; increases by exactly 1 per accepted update |
| `config_document` | JSON document | Required; complete validated configuration; non-secret values and permitted secret-reference names only |
| `updated_at` | UTC timestamp | Required; matches accepted configuration update |

The 1:1 FK ensures every registered Agent has exactly one current configuration. Registration must create the Agent and its initial configuration atomically. Updates must compare the expected revision and atomically replace the whole validated document, increment revision, and update timestamp; concurrent stale updates must fail without partial writes. Archived Agents are read-only.

This table does **not** store historical config snapshots. Configuration audit history is a later concern; revision values must nevertheless never be reused, including after restore, under the domain contract.

### `tasks`

One row per logical Task definition/work record.

| Column | Logical type | Rules |
|---|---|---|
| `task_id` | UUID | PK; stable identity |
| `agent_id` | UUID | Required FK to owning Agent |
| `schedule_id` | UUID | Nullable FK; set only when produced by a Schedule |
| `task_type` | text | Required; catalog/validation owned by later runtime work |
| `input_document` | JSON/document or bounded payload | Required; immutable from queued state; max 256 KiB per contract |
| `expected_output` | JSON/document | Optional; schema/catalog deferred |
| `priority` | integer | Required; 1–5; default 3 |
| `status` | text/enum | Required; only approved Task states |
| `max_attempts` | integer | Required; 1–10; default 3; total attempts including first |
| `retry_policy` | JSON/document | Required snapshot of approved retry policy; immutable after creation |
| `timeout_seconds` | integer | Required; 1–86400; default 300; snapshotted per Task |
| `output_document` | JSON/document | Nullable; max 1 MiB; stored only after output validation and successful final transition |
| `created_at`, `updated_at` | UTC timestamps | Required |
| `finished_at` | UTC timestamp | Nullable; set on final state |

**Constraints and indexes:** PK; FK to Agent; optional FK to Schedule; check numeric domains; index on `(agent_id, status, priority)` for registry/dispatch queries and on `created_at` for history access. State transition validation and the requirement that an Agent be enabled at creation/dispatch are transactional application invariants.

### `schedules`

One row per Schedule timing definition.

| Column | Logical type | Rules |
|---|---|---|
| `schedule_id` | UUID | PK |
| `agent_id` | UUID | Required FK to Agent |
| `schedule_definition` | JSON/document | Required validated timing rule; exact schema/library deferred |
| `timezone` | text | Required IANA timezone identifier |
| `status` | text/enum | Required approved active/suspended/archived/completed states |
| `created_at`, `updated_at` | UTC timestamps | Required |
| `next_due_at` | UTC timestamp | Nullable derived scheduling cursor; semantics and persistence choice to be confirmed during scheduler phase |

A Schedule owns timing, not Task content or execution result. It may produce at most one Task per due occurrence. A due occurrence for a disabled Agent creates no Task. Archiving an Agent requires all its Schedules to be non-active. Scheduler cursor, deduplication, and rescheduling mechanics are not locked by this schema proposal.

### `executions`

One row per attempt of one Task; final outcomes are retained.

| Column | Logical type | Rules |
|---|---|---|
| `execution_id` | UUID | PK |
| `task_id` | UUID | Required FK to Task |
| `attempt_number` | integer | Required; positive; unique per Task |
| `worker_id` | UUID | Nullable FK to Worker; current/recorded runner as contract permits |
| `status` | text/enum | Required approved Execution states |
| `started_at`, `finished_at` | UTC timestamp | Nullable/required according to state contract |
| `lease_expires_at` | UTC timestamp | Nullable while not leased; lease semantics deferred to runtime implementation |
| `result_document` | JSON/document | Nullable; result storage follows output-validation contract |
| `error_kind`, `error_summary` | text | Nullable; sanitized; no secrets |
| `created_at` | UTC timestamp | Required |

**Constraints and indexes:** PK; FK to Task and nullable FK to Worker; unique `(task_id, attempt_number)`; index on `(status, lease_expires_at)` for recovery/lease queries and on `task_id, created_at` for history. Final outcomes are append-only in meaning; corrections must not silently rewrite history.

### `workers`

A record of runtime Worker identity and latest known health/lease metadata, not an Agent or Task definition.

| Column | Logical type | Rules |
|---|---|---|
| `worker_id` | UUID | PK |
| `status` | text/enum | Required approved Worker lifecycle/health state |
| `capacity` | integer | Required; positive |
| `heartbeat_at` | UTC timestamp | Nullable until first accepted heartbeat |
| `started_at`, `stopped_at` | UTC timestamp | Required start; nullable stop |
| `process_reference` | text | Nullable, non-authoritative local/runtime reference; never a security credential |

Worker liveness and an individual Execution lease are distinct. A lost Worker does not itself imply every lease has expired. Heartbeat and lease fencing requirements remain defined by the domain contract and must be enforced transactionally by runtime work.

### `plugins`

One row per installed Plugin package/version identity, independent of Agent capability selection.

| Column | Logical type | Rules |
|---|---|---|
| `plugin_id` | UUID | PK; stable local registry identity |
| `plugin_key` | text | Required manifest/package identity |
| `version` | text | Required package version |
| `manifest_document` | JSON/document | Required validated manifest; declared permissions are requests, not grants |
| `origin` | text | Required provenance; sanitized |
| `content_hash` | text | Nullable until integrity mechanism is implemented |
| `status` | text/enum | Required approved installed/enabled/disabled/removed states |
| `installed_at`, `updated_at` | UTC timestamp | Required |

Unique candidate constraint: `(plugin_key, version)`. The precise handling of multiple origins or side-by-side package versions requires implementation review. Arbitrary third-party Plugin execution remains prohibited until enforceable OS-level isolation is implemented and tested.

Agent-to-Plugin capability selection remains in the Agent configuration document for this initial proposal. It is not equivalent to a permission grant.

## 3. Event and Message persistence — explicitly unresolved

The domain model describes Event as an immutable fact record and Message as a communication envelope. However, ADR 0013 is still **Proposed** and explicitly defers transport and storage. Therefore this document does not finalize Event/Message tables, delivery cursors, ordering, acknowledgements, retries, or Message retention.

If ADR 0013 is accepted and Phase 3 storage scope confirms durable records, a candidate design may use:
- `events`: UUID identity, type, schema version, occurrence time, payload, provenance, and optional related domain-record identifiers; append-only semantics.
- `messages`: UUID identity, sender/recipient references, kind, payload or Event reference, separate correlation and causation identifiers, and only those delivery/trace fields approved by a transport design.

These are conditional candidates, not approved schema or implementation instructions. Event/Message payloads must contain no secrets. Domain state-change Events are to be retained with history; notification/non-authoritative Events may have configurable retention. Message storage and causation-reference validation remain deferred.

## 4. Relationship overview

```mermaid
erDiagram
    AGENTS ||--|| AGENT_CONFIGS : has_current_config
    AGENTS ||--o{ TASKS : owns
    AGENTS ||--o{ SCHEDULES : defines
    SCHEDULES o|--o{ TASKS : produces
    TASKS ||--o{ EXECUTIONS : has_attempts
    WORKERS o|--o{ EXECUTIONS : runs
```

Plugin records are a separate registry; per-Agent capability selection is part of the Agent configuration. Event/Message relationships are omitted from the diagram until ADR 0013 and persistence scope are resolved.

## 5. Integrity, lifecycle, and transactional requirements

The database design must support—not replace—the domain invariants:

- Agent registration creates its definition and initial configuration in one transaction.
- Agent name conflict detection and write are atomic; concurrent duplicate normalized names cannot both succeed.
- Config update uses expected-revision compare-and-set and writes the entire validated document atomically.
- Agent Enable/Disable/Stop/Archive and related Task/Schedule preconditions are transactionally enforced; Archive cannot succeed unless Agent is disabled, all owned Tasks are final, and all Schedules are non-active.
- Task creation and Execution start verify current Agent status and enforce allowed state transitions.
- Execution attempt number is unique within a Task; one Task may have zero or more attempts.
- Foreign-key consistency and restore integrity checks prevent dangling references.
- Deleting history is never automatic. Explicit user-approved deletion requires a valid recent backup and an audit record. Audit and permission history are never automatically deleted.
- Database snapshot/backup must represent one consistent point in time and include schema/migration version, domain records, retained history, plugin metadata, and archive references.

## 6. Indexing and performance posture

Initial indexes should support common registry, dispatch, and history access patterns without speculative over-indexing:

- Agent normalized active-name uniqueness.
- Task lookup by Agent and status, plus priority ordering.
- Schedule lookup by Agent and status, and due-time lookup if `next_due_at` is retained.
- Execution lookup by Task and attempt number; status/lease expiry for recovery.
- Plugin lookup by package identity and version.

Additional indexes must be justified by measured query patterns and should account for write overhead and portability.

## 7. Open decisions and deferred implementation

This proposal does not select or implement:

- SQLAlchemy mapping details, session lifecycle, transaction isolation, locking, or compare-and-set mechanism.
- Database engine and production deployment; PostgreSQL compatibility is a later roadmap task.
- Alembic configuration, migration files, migration policy, and rollback strategy.
- Schedule cursor/deduplication/rescheduling details.
- Event/Message storage and transport while ADR 0013 remains Proposed.
- Permission grant tables, audit table schema, or enforcement; permission schema and enforcement are assigned to later roadmap tasks.
- Secret manager, credential storage, or secret resolution.
- Plugin sandbox technology, signature verification, or third-party execution.
- Result/artifact external storage and configurable retention implementation.
- Backup/export/restore tooling and revision high-water-mark storage.

## 8. Review checklist

Before this design is accepted, verify:

- All proposed columns and relationships align with the approved domain model.
- Lifecycle, state-transition, and atomicity requirements are represented without claiming they are implemented.
- No raw secret storage is introduced.
- Retention and recovery rules are respected.
- ADR 0013 remains Proposed and no Event/Message storage decision is accidentally finalized.
- Schema choices remain portable and do not prematurely lock the project to a database engine.
