# Agent Registry

**Status:** Registry, configuration, and lifecycle transitions are accepted on main through PRs #21, #22, and #23.  
**Scope:** Persistent Agent identity and metadata, the required initial configuration row, Registry create/read/list/update operations, and accepted lifecycle transitions from p3-lifecycle PR #23.

## Persistence model

- agents stores immutable UUID v4 identity, display name, normalized name_key, description, persisted status, and UTC timestamps.
- agent_configs stores the one current configuration envelope (schema_version, revision) and JSON payload. The payload excludes the envelope.
- Registration creates an Agent in disabled state and its initial config in one Database.session_scope() transaction.
- The initial config is schema version 1, revision 1, deterministic execution mode, and empty capabilities, permissions, and task defaults.
- The empty Alembic root revision remains unchanged. Revision 0002_agent_registry creates the domain tables.

The two tables use a deferred circular foreign-key pair. agents.config_id references agent_configs.agent_id, and agent_configs.agent_id references agents.agent_id; a check requires agents.agent_id = agents.config_id. Both constraints are deferred until transaction commit. Therefore an Agent or config cannot be committed without its counterpart. SQLite connections explicitly enable foreign-key enforcement. The migration creates the tables in dialect-compatible order and the PostgreSQL path remains subject to the separate p3-postgres acceptance task.

## Name rules

- Trim leading/trailing whitespace and normalize the display name to Unicode NFC.
- Require 1–100 characters and reject control/format characters.
- Compute name_key as NFC of the case-folded normalized name.
- A partial unique index protects name_key while status is not archived.
- Archived names remain stored but can be reused by a new Agent with a new UUID.

The database unique index is authoritative for concurrent writes. A preflight query is not used as a substitute for atomic uniqueness.

## Registry API

AgentRegistry is a persistence service bound to a caller-owned SQLAlchemy Session. Every operation must run inside Database.session_scope().

- register_agent(name, description=""): create a disabled Agent and its default config.
- get_agent(agent_id): return the Agent and current config by UUID.
- list_agents(include_archived=False, limit=100, offset=0): list in stable creation/UUID order; archived rows are excluded by default.
- update_agent(agent_id, name=None, description=None): update only mutable metadata. UUID, status, creation time, and config revision are not user-editable.

`AgentLifecycleService` provides the separate lifecycle operations:

- `enable_agent(agent_id)`: validate the stored configuration, then atomically transition disabled to enabled.
- `disable_agent(agent_id)`: atomically transition enabled to disabled without cancellation.
- `stop_agent(agent_id)`: atomically transition enabled to disabled and return a cooperative-cancellation request for the future runtime caller.
- `archive_agent(agent_id)`: atomically transition disabled to terminal archived and set archived_at.

All other transitions are rejected. The service uses a conditional update guarded by expected source status and the previously observed updated_at timestamp. It is bound to a caller-owned Session; Database.session_scope() owns commit/rollback and closure.

Physical deletion is intentionally absent. Archive is terminal and read-only. The current Phase 3 schema has no Task or Schedule tables; before those are introduced, Archive must gain atomic finality/inactivity checks for those records. The future Scheduler/Worker/Orchestrator must enforce the domain's enabled-state fencing for assignments and execution starts. Configuration retrieval, validation, and revisioned updates are implemented and accepted on main through PR #22; permission grant approval and enforcement remain Phase 6 work.

## Transaction and timestamp guarantees

- Database.session_scope() owns commit/rollback and always closes the Session.
- Agent and initial config inserts occur in one transaction; failure rolls both back.
- All stored timestamps are aware UTC values. SQLite's naive timestamp results are restored as UTC-aware Python datetimes by the SQLAlchemy type decorator.
- created_at is immutable. updated_at changes on accepted metadata, configuration, or lifecycle updates.
- Database checks constrain stored status to disabled, enabled, or archived and enforce archived_at iff status is archived.
- No raw credentials are stored in Agent metadata or configuration.

## Deferred work

- Permission grant schema, authorization provenance, and approval/enforcement: Phase 6 (p6-permissions, p6-approval).
- Task/Schedule admission fencing and Archive dependency checks: future Phase 4/5 persistence and dispatch work.
- Phase-wide SQLite database, migration, Registry, configuration, and lifecycle integration coverage: accepted on main through PR #24.
- PostgreSQL validation and operational path: p3-postgres.
- Task, Schedule, Execution, Worker, Plugin, Event, and Message persistence: later roadmap tasks.
