# Database Schema Design

**Status:** The agents and agent_configs tables are implemented by p3-registry; tasks and queue_counters by p4-dispatch; the Schedule definition table by p4-intervals. Occurrence, Execution, and Worker persistence remain deferred.  
**Scope:** Logical relational schema and integrity requirements. The implemented Agent subset is described in agent-registry.md; this document remains the normative logical schema for deferred entities.

This document translates the normative contracts in `domain-model.md`, `security-model.md`, and `data-retention-and-recovery.md` into a persistence model. The Agent subset described below is implemented by `p3-registry`; remaining tables and mechanisms are proposed or deferred.

## 1. Design principles

- Use stable opaque UUID identifiers as primary keys for domain records; never use names or row positions as references.
- Store timestamps as timezone-aware UTC values. Persist lifecycle state and domain data separately from transient process state.
- Keep each Agent's configuration independent and preserve the normative `schema_version` and monotonic `revision` contract.
- Use foreign keys and database constraints for referential integrity where feasible; use transactions for multi-record invariants and lifecycle operations.
- Preserve final Task and Execution history. Archive is a lifecycle state, not automatic deletion.
- Never store raw credentials in metadata, configuration, Event/Message payloads, results, or logs. Persist secret references only where a later contract defines their format.
- Default-deny security rules remain application policy; database rows or Plugin declarations do not themselves grant permissions.
- Schema/migration version and backup/recovery metadata must be recoverable. Exact migration mechanics belong to implementation work.

## 2. Proposed tables

Logical types below are database-neutral. UUID, text, integer, boolean, JSON document, and UTC timestamp are illustrative. Concrete SQLAlchemy and database mappings remain Phase 3 implementation decisions.

### `agents`

One row per persistent Agent definition.

| Column | Logical type | Rules |
|---|---|---|
| `agent_id` | UUID | PK; required; immutable; globally unique; never reused |
| `config_id` | UUID | Required unique FK to agent_configs.agent_id; equals agent_id; deferred to transaction commit |
| `name` | text | Required; 1–100 characters after trimming; human-readable; not an identifier |
| `name_key` | text | Required; NFC + trimmed + case-folded comparison key; unique among non-archived Agents |
| `description` | text | Required; default empty; max 1000 characters; no secrets |
| `status` | text/enum | Required; stored values: `disabled`, `enabled`, `archived`; `created` is transient and never stored |
| `created_at` | UTC timestamp | Required; immutable |
| `updated_at` | UTC timestamp | Required; never decreases; changes with every accepted definition/config/status change |
| `archived_at` | UTC timestamp | Nullable; present iff status is `archived`; immutable once set |

**Constraints and indexes:** PK on agent_id; unique config_id; config_id = agent_id; deferred FK to agent_configs.agent_id; check status domain; check archived timestamp/status consistency; partial unique index on name_key for rows not archived. Name validation and atomic conflict handling must match the domain contract.

**Implemented mapping (p3-registry):** agents.config_id is a required, unique, deferred FK to agent_configs.agent_id; agent_configs.agent_id is a deferred FK to agents.agent_id. Both use the same UUID, enforced by a check constraint. The circular deferred pair enforces total participation at transaction commit: neither side can be committed alone. SQLite creates the forward-referencing table first; PostgreSQL creates the Agent table first and adds the reverse FK after both tables exist.

### `agent_configs`

Exactly one current configuration per Agent. The conceptual configuration document defined by the domain contract includes `schema_version`, `revision`, `execution_mode`, `model_provider`, `capabilities`, `permissions`, and `task_defaults`.

For an unambiguous persisted representation, this proposal stores the version envelope in dedicated columns and stores only the remaining configuration payload in `config_document`. The logical configuration returned to domain code is reconstructed from these columns and the payload; the envelope must not be duplicated inside the JSON payload.

| Column | Logical type | Rules |
|---|---|---|
| `agent_id` | UUID | PK and FK to `agents.agent_id`; no cascade deletion |
| `schema_version` | integer | Required; currently supported value is 1; authoritative version envelope |
| `revision` | integer | Required; starts at 1; increases exactly by 1 per accepted config update; authoritative CAS value |
| `config_document` | JSON document | Required; complete validated payload excluding `schema_version` and `revision`; contains non-secret values and permitted secret-reference names only |
| `updated_at` | UTC timestamp | Required; same accepted update as the Agent's `updated_at` |

The primary-key and deferred circular FK relationship guarantees exactly one configuration for every committed Agent. The same UUID is used for agents.agent_id, agents.config_id, and agent_configs.agent_id; a check constraint prevents cross-linking one Agent to another Agent's configuration. Registration writes both rows in one transaction. Updates validate the whole reconstructed document, compare the expected revision, reject archived Agents, and atomically replace the complete payload while incrementing revision and updating both timestamps. Concurrent stale updates fail without partial writes. Status transitions do not change revision. Archived configurations are read-only.

This table does not store historical configuration snapshots. Revision values must never be reused, including after restore; the Phase 13 high-water-mark mechanism remains deferred.

### `tasks`

One row per logical Task. The Task is distinct from its Execution attempts. The base Task columns and durable queue admission are implemented by p4-dispatch; Schedule ownership constraints, occurrence uniqueness, execution transitions, and Worker acquisition are intentionally deferred to their roadmap tasks.

| Column | Logical type | Rules |
|---|---|---|
| `task_id` | UUID | PK; stable, immutable, globally unique |
| `agent_id` | UUID | Required immutable FK to owning Agent |
| `schedule_id` | UUID | Nullable FK; populated only for Schedule-originated Tasks |
| `scheduled_for` | UTC timestamp | Nullable; required with `schedule_id` for Schedule source; occurrence time |
| `source_kind` | text/enum | Required; exactly `manual` or `schedule`; immutable |
| `task_type` | text | Required namespaced catalog identifier; immutable |
| `task_type_version` | integer | Required positive integer starting at 1; immutable; selects input/output schemas |
| `input_document` | JSON/document | Required validated structured input; max 256 KiB; immutable from queued onward |
| `expected_output` | JSON/document | Optional; schema/catalog deferred |
| `priority` | integer | Required; 1–5; default 3; mutable only before execution starts |
| `status` | text/enum | Required; exactly `pending`, `queued`, `running`, `succeeded`, `failed`, or `cancelled` |
| `retry_policy` | JSON/document | Required immutable resolved policy: `max_attempts` (1–10), `retry_base_delay_seconds` (1–600), `retry_max_delay_seconds` (at least base, at most 86400) |
| `timeout_seconds` | integer | Required; 1–86400; default 300; resolved per-attempt timeout; immutable |
| `attempts_used` | integer | Required; starts at 0; incremented atomically when an attempt starts; never decreases or exceeds retry_policy.max_attempts |
| `next_attempt_at` | UTC timestamp | Nullable; present only while queued with a retry delay pending |
| `queue_seq` | integer | Nullable; present while queued; assigned atomically on queue entry and every return to queued; unique among queued Tasks |
| `output_document` | JSON/document | Present iff status is `succeeded`; validated; max 1 MiB; absent otherwise |
| `created_at`, `updated_at` | UTC timestamps | Required; created_at immutable; updated_at never decreases |

**Constraints and indexes:** PK; FK to Agent; for Schedule-originated Tasks, a composite FK `(schedule_id, agent_id)` to a unique `(schedule_id, agent_id)` key on `schedules`, so a Task cannot reference another Agent's Schedule; check source shape (manual has no Schedule occurrence fields; schedule has both schedule_id and scheduled_for); check status domain; numeric/range checks; check output/status consistency; check attempts_used range; index for dispatch by `(agent_id, status, priority, queue_seq)`; index on created_at for history. A unique constraint on `(schedule_id, scheduled_for)` for Schedule-originated Tasks provides occurrence-level duplicate protection, in addition to the occurrence ledger below. Queue sequence allocation and lifecycle/fencing invariants require transactions.

`max_attempts` has one persisted source of truth: the immutable `retry_policy.max_attempts` value. It is not duplicated as a second Task column. The Task's resolved retry policy and timeout are snapshots; later Agent defaults do not alter existing Tasks.

**p4-dispatch implementation boundary:** The current migration stores `source_kind`, `schedule_id`, and `scheduled_for` for future Schedule-originated Tasks, but does not yet add a Schedule FK or occurrence uniqueness because the Schedule and idempotency tasks own those constraints. The queue admits only Task types accepted by an injected catalog validator. It persists the Task as `pending` and atomically transitions it to `queued` with a monotonically allocated `queue_seq`. A partial unique index enforces uniqueness among currently queued Tasks. Queue ordering is priority descending, then `queue_seq` ascending. Worker claim, retries, leases, and execution are not implemented here.

### `schedules`

One row per Schedule timing definition. The base definition, Agent FK, and trigger document are implemented by p4-intervals; occurrence cursors, Task occurrence uniqueness, and runtime execution state remain deferred.

| Column | Logical type | Rules |
|---|---|---|
| `schedule_id` | UUID | PK; stable and immutable |
| `agent_id` | UUID | Required FK to Agent |
| `schedule_kind` | text/enum | Required; exactly `one_time` or `recurring` |
| `schedule_definition` | JSON/document | Required validated timing rule; exact schema/library deferred |
| `timezone` | text | Required IANA timezone identifier |
| `missed_occurrence_policy` | text/enum | Required; `skip` or `run_once_on_recovery`; default skip |
| `status` | text/enum | Required stored values: `active`, `suspended`, `completed`, `archived`; `created` is transient |
| `created_at`, `updated_at` | UTC timestamps | Required |
| `next_due_at` | UTC timestamp | Nullable scheduling cursor; derived/cursor semantics are finalized with Scheduler work |

**Constraints and indexes:** PK on `schedule_id`; FK to Agent; unique `(schedule_id, agent_id)` to provide the referenced key for the Task composite ownership FK; check `schedule_kind`, stored status, and missed-occurrence policy domains. Index active due-time evaluation as finalized by Scheduler implementation.

A Schedule owns timing, not Task content or execution results. Its stored lifecycle is `active`, `suspended`, `completed`, or `archived`; `created` is transient. A one-time Schedule may become `completed` only after its sole occurrence is consumed or resolved under the missed-occurrence policy. Recurring Schedules do not use `completed` as a normal firing state. Creation is permitted for a disabled Agent but not an archived Agent. A due occurrence creates a Task only if the Schedule is active and its Agent is currently enabled, verified atomically. Agent suppression is recorded and never replayed later. Scheduler downtime recovery applies only to missed occurrences under the selected policy; it must never create a burst of missed Tasks.

### `schedule_occurrences`

Durable ledger for each evaluated occurrence. This table is required by the domain contract's persistent idempotency rule; in-memory deduplication is insufficient.

| Column | Logical type | Rules |
|---|---|---|
| `schedule_id` | UUID | PK component and FK to Schedule |
| `scheduled_for` | UTC timestamp | PK component; occurrence identity in UTC |
| `outcome` | text/enum | Required; records created, suppressed, skipped, or missed/recovery-pending outcome as defined by Scheduler |
| `task_id` | UUID | Nullable FK to Task; present only when this occurrence created a Task |
| `evaluated_at` | UTC timestamp | Required; when the occurrence decision was durably recorded |
| `details` | JSON/document | Optional bounded, non-secret policy/result details; not an authoritative substitute for entity state |

**Constraints:** composite PK/unique key `(schedule_id, scheduled_for)`; FK to Schedule; nullable FK to Task; unique constraint on non-null `task_id` so one Task cannot be linked to multiple occurrences; enforce that the linked Task's `schedule_id` and `scheduled_for` equal this occurrence's pair (via composite key/FK or equivalent transactionally enforced constraint). Recording the occurrence decision and creating its Task must be one atomic operation. Re-evaluation of an existing occurrence returns its recorded outcome and never creates a duplicate Task. The exact vocabulary and recovery workflow are Scheduler implementation decisions, but durable uniqueness is not optional.

### `executions`

One row per attempt of one Task. Execution state and Task state are distinct.

| Column | Logical type | Rules |
|---|---|---|
| `execution_id` | UUID | PK; stable, immutable, globally unique |
| `task_id` | UUID | Required FK to Task |
| `attempt_number` | integer | Required positive integer; unique per Task; equals attempts_used after increment |
| `state` | text/enum | Required; exactly `created`, `leased`, `running`, `succeeded`, `failed`, or `cancelled`; there is no `expired` state |
| `worker_id` | UUID | Nullable FK to Worker; absent in created; assigned once at first lease and never changes |
| `created_at` | UTC timestamp | Required; immutable |
| `leased_at` | UTC timestamp | Nullable; present from leased onward; immutable |
| `started_at` | UTC timestamp | Nullable; present from running onward; immutable |
| `last_heartbeat_at` | UTC timestamp | Nullable; updated only by accepted Worker heartbeat lease renewal while leased/running |
| `lease_expires_at` | UTC timestamp | Nullable; present while leased/running; renewed only by accepted Worker heartbeat |
| `timeout_at` | UTC timestamp | Nullable; present from running onward; equals started_at + Task.timeout_seconds; immutable |
| `cancellation_requested_at` | UTC timestamp | Nullable; set when cancellation is accepted for this attempt |
| `cancellation_requested_by` | text/reference | Nullable actor reference; paired with cancellation timestamp |
| `finished_at` | UTC timestamp | Nullable; required for final states; immutable |
| `result_document` | JSON/document | Present iff state is succeeded; validated result |
| `error_kind` | text | Present iff state is failed; catalog-defined; sanitized |
| `error_summary` | text | Present iff state is failed; sanitized; no secrets |

**Constraints and indexes:** PK; FK to Task and nullable FK to Worker; unique `(task_id, attempt_number)`; enforce at most one non-final Execution per Task using a partial unique constraint or equivalent transactional mechanism; state/timestamp/result/error consistency checks; index on `(state, lease_expires_at)` for lease recovery and `(task_id, created_at)` for history. Final outcomes are immutable and append-only in meaning.

Worker ownership, lease fencing, timeout precedence, and cancellation are transactionally enforced by later runtime work. Lease expiry is an event that finalizes the Execution as failed with `lease_expired`; it is not a persisted lifecycle state. Worker success/failure after timeout or lease expiry must be rejected.

### `workers`

A record of runtime Worker identity and latest health/capacity metadata, not an Agent or Task definition.

| Column | Logical type | Rules |
|---|---|---|
| `worker_id` | UUID | PK; immutable; new process restart receives a new identity |
| `state` | text/enum | Required; exactly `starting`, `registering`, `ready`, `draining`, `lost`, or `stopped` |
| `capacity` | integer | Required concurrency limit; integer 1–1000; set at registration |
| `heartbeat_interval` | integer | Required positive seconds |
| `lease_duration` | integer | Required positive seconds; at least 2 × heartbeat_interval |
| `last_worker_heartbeat_at` | UTC timestamp | Nullable until first accepted heartbeat |
| `worker_liveness_deadline` | UTC timestamp | Nullable; last accepted heartbeat + lease_duration |
| `started_at` | UTC timestamp | Required |
| `stopped_at` | UTC timestamp | Nullable |
| `host` | text | Nullable descriptive metadata only; never identity or authorization |
| `process_reference` | text | Nullable descriptive process reference (for example OS process ID); never identity, authority, or a credential |

Worker liveness and each Execution lease are independent. A lost Worker cannot acquire work or renew leases; existing leases remain held until each Execution reaches its own valid final state or lease expiry. One expired Execution lease does not mark an otherwise heartbeating Worker lost. Capacity slots are held from lease grant until the associated Execution becomes final. `lease_duration` must be at least twice `heartbeat_interval`. Host/process metadata never identifies or authorizes a Worker. A lost Worker does not recover; a restarted process receives a new `worker_id`. A draining Worker acquires no new work and may become stopped only after all capacity slots are released.

### `plugins`

One row per installed Plugin package/version identity, independent of per-Agent capability selection.

| Column | Logical type | Rules |
|---|---|---|
| `plugin_id` | UUID | PK; stable local registry identity |
| `plugin_key` | text | Required manifest/package identity |
| `version` | text | Required package version |
| `manifest_document` | JSON/document | Required validated manifest; declared permissions are requests, not grants |
| `origin` | text | Required provenance; sanitized |
| `content_hash` | text | Nullable until integrity mechanism is implemented |
| `status` | text/enum | Required stored lifecycle state: `installed`, `enabled`, `disabled`, or `uninstalled`; `uninstalled` is terminal. Pre-installation `discovered` and `verified` candidates are not rows in this installed-Plugin registry. |
| `installed_at`, `updated_at` | UTC timestamps | Required |

Unique candidate constraint: `(plugin_key, version)`. Handling multiple origins or side-by-side versions requires implementation review. Arbitrary third-party Plugin execution remains prohibited until enforceable OS-level isolation is implemented and tested.

Agent-to-Plugin capability selection remains in the Agent configuration payload. It is not equivalent to a permission grant. Plugin lifecycle state is global; capability selection is per Agent.

## 3. Event persistence; Message delivery remains deferred

The normative Event and Message contract in `domain-model.md` explicitly requires recorded Events to be persistent and backed up, and assigns Event/Message persistence schema and atomic recording to Phase 3. ADR 0013 remains **Proposed** and defers transport/delivery mechanics; that status does not cancel the Phase 3 Event persistence requirement. This proposal therefore includes the minimum append-only Event record below, while leaving Message persistence and all delivery machinery unresolved. If ADR 0013 is later revised, this schema must be reconciled with the accepted decision before implementation.

### `events`

One immutable row per accepted domain Event. Event recording and the owning entity state transition must commit atomically where both are persisted.

| Column | Logical type | Rules |
|---|---|---|
| `event_id` | UUID | PK; immutable; globally unique; never reused |
| `event_type` | text | Required namespaced past-tense type from trusted catalog; immutable |
| `schema_version` | integer | Required positive integer; validated with `event_type`; immutable |
| `occurred_at` | UTC timestamp | Required producer occurrence time; immutable |
| `recorded_at` | UTC timestamp | Required platform-assigned acceptance time; immutable |
| `producer` | JSON/document | Required validated typed component reference, including owning `agent_id` or `worker_id` where applicable; immutable |
| `subject` | JSON/document | Required validated set of one or more stable `(entity_type, entity_id)` references; immutable |
| `correlation_id` | UUID | Nullable trace identifier; not identity or authorization |
| `causation_id` | UUID/text reference | Nullable immediate Event or Message reference; cycle/reference validation remains deferred under ADR 0013 |
| `payload` | JSON/document | Required validated payload; maximum 64 KiB serialized UTF-8; immutable; no secrets or executable content |
| `metadata` | JSON/document | Optional flat map of at most 32 short string entries and 8 KiB serialized; no secrets or raw payload copies |

**Constraints and indexes:** PK on `event_id`; positive schema-version check; required-field and payload/metadata size validation; immutable append-only semantics; indexes may support subject lookup and event-type/time filtering but must not imply global ordering. Do not add a global sequence, delivery cursor, acknowledgement state, or exactly-once guarantee. Event retention/deletion follows the explicit retention process; backup and restore preserve Event identity and schema version. No Message table, Message metadata column, delivery state, broker, queue, retry policy, or transport is selected here.

Event and Message payloads must contain no secrets. Event metadata rules apply only to Event metadata. Causation-reference validation and referenced Message retention remain deferred by ADR 0013.

## 4. Relationship overview

```mermaid
erDiagram
    AGENTS ||--|| AGENT_CONFIGS : has_current_config
    AGENTS ||--o{ TASKS : owns
    AGENTS ||--o{ SCHEDULES : defines
    SCHEDULES ||--o{ SCHEDULE_OCCURRENCES : records
    SCHEDULES o|--o{ TASKS : produces
    TASKS ||--o{ EXECUTIONS : has_attempts
    WORKERS o|--o{ EXECUTIONS : leases
```

Plugin records are a separate registry; per-Agent capability selection is part of Agent configuration. Event records are persisted independently with polymorphic producer and subject references as defined in section 3; this logical overview does not draw those references as foreign-key relationships. Message records and delivery relationships remain outside this proposal.

## 5. Integrity, lifecycle, and transactional requirements

The database design must support—not replace—the domain invariants:

- Agent registration stores the Agent in `disabled` state with its initial configuration in one transaction; `created` is never stored.
- Agent normalized active-name uniqueness and rename are atomic; concurrent duplicate names cannot both succeed. Every stored Agent has exactly one configuration; the 1:1 FK alone is insufficient, so total participation is enforced transactionally and checked on restore.
- Config update validates the complete reconstructed document, uses expected-revision compare-and-set, rejects archived Agents, and atomically stores payload, revision, and timestamps.
- Agent Enable/Disable/Stop/Archive transitions verify expected state and all preconditions atomically. Archive requires disabled Agent, all Tasks final, and all Schedules non-active.
- Task creation atomically verifies the owning Agent is enabled. Task state transitions atomically update related fields, including attempts_used, next_attempt_at, queue_seq, and output.
- Task source shape is consistent: manual Tasks have no Schedule occurrence; Schedule Tasks identify exactly one `(schedule_id, scheduled_for)` occurrence.
- Schedule occurrence recording and Task creation are atomic and unique by `(schedule_id, scheduled_for)`. Composite ownership references ensure a Task cannot point to another Agent's Schedule; one Task can link to at most one occurrence. Disabled/archived Agent occurrences are durably suppressed and never replayed.
- Execution attempt number is unique within a Task; at most one active attempt exists per Task; Task is running exactly while one attempt is active.
- Execution state transitions use compare-and-set and current lease ownership; stale Workers cannot renew, start, or finalize an attempt.
- Worker liveness and Execution lease expiry are independent. A Worker heartbeat renews only its own current non-final Execution leases in the same atomic operation.
- Foreign-key consistency and restore integrity checks prevent dangling references. Accepted Event records are append-only and their insertion is atomic with the owning persisted state transition.
- Deleting history is never automatic. Explicit user-approved deletion requires a valid recent backup and an audit record. Audit and permission history are never automatically deleted.
- A consistent backup includes schema/migration version, domain records, retained history, Plugin metadata, and archive references. Restore must preserve identifier and revision non-reuse guarantees.

## 6. Indexing and performance posture

Initial indexes should support contract-defined access patterns without speculative over-indexing:

- Agent normalized active-name uniqueness.
- Task dispatch by Agent, status, priority, and queue sequence.
- Schedule due-time evaluation and durable occurrence uniqueness.
- Execution lookup by Task/attempt number, active-attempt uniqueness, state/lease expiry.
- Worker state/liveness deadline.
- Plugin package identity and version.

Additional indexes must be justified by measured query patterns and account for write overhead and portability.

## 7. Open decisions and deferred implementation

This proposal does not select or implement:

- SQLAlchemy mapping details, session lifecycle, transaction isolation, locking, compare-and-set, and cross-database partial-constraint strategies.
- Database engine and production deployment; PostgreSQL compatibility is a later roadmap task.
- Alembic configuration, migration files, migration policy, and rollback strategy.
- Exact Schedule definition format, daylight-saving resolution, cursor algorithm, and missed-occurrence recovery workflow.
- Exact occurrence outcome vocabulary and Scheduler execution mechanics; durable uniqueness and atomicity remain required.
- Message persistence, transport, delivery state, broker/queue selection, retry policy, and delivery guarantees remain deferred while ADR 0013 is Proposed. Event persistence schema and atomic recording are in scope here as required by the Phase 3 domain contract; this proposal does not select Event transport or delivery mechanics.
- Permission grant tables, audit table schema, or enforcement; permission schema and enforcement are assigned to later roadmap tasks.
- Secret manager, credential storage, or secret resolution.
- Plugin sandbox technology, signature verification, or third-party execution.
- Result/artifact external storage and configurable retention implementation.
- Backup/export/restore tooling and revision high-water-mark storage.

## 8. Review checklist

Before this design is accepted, verify:

- Every persisted field, state, and relationship aligns with the normative domain model.
- Task provenance, type version, retry counters, queue ordering, and output-state consistency are represented.
- Schedule occurrence uniqueness is durable and can be committed atomically with Task creation; Task/Schedule ownership is enforced across Agent boundaries and each Task links to at most one occurrence.
- Execution lifecycle, lease, heartbeat, timeout, cancellation, and final outcome fields align with the domain contract.
- Worker liveness remains distinct from individual Execution lease expiry; Worker and Plugin lifecycle states match their normative contracts.
- Configuration version/revision have one unambiguous persisted source of truth, and every stored Agent is guaranteed exactly one configuration (not merely at most one).
- Event persistence and atomic recording meet the Phase 3 domain requirement; Message storage and transport/delivery mechanics remain unresolved.
- Lifecycle, state-transition, fencing, and atomicity requirements are represented without claiming implementation.
- No raw secret storage is introduced.
- Retention and recovery rules are respected.
- ADR 0013 remains Proposed; this schema does not finalize Message persistence, transport, delivery guarantees, or causation-reference retention.
- Schema choices remain portable and do not prematurely lock the project to a database engine.
