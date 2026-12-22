# Agent Lifecycle

**Status:** Implemented in the p3-lifecycle pull request; exact-head validation and merge are pending.  
**Scope:** Enable, Disable, Stop, and Archive transitions for the persistent Agent definition. This task does not implement Scheduler dispatch, Worker processes, Execution persistence, Task/Schedule persistence, or runtime cancellation.

## State machine

The persisted states are `disabled`, `enabled`, and `archived`. `created` is transient and is never stored.

| Operation | Required source | Result | Semantics |
| --- | --- | --- | --- |
| Enable | `disabled` | `enabled` | Validate the complete stored configuration before enabling. Enabling does not start a process or grant permissions. |
| Disable | `enabled` | `disabled` | Prevents future assignments and Execution starts. Does not cancel work already running. |
| Stop | `enabled` | `disabled` | Same state transition as Disable and returns an explicit cooperative-cancellation request for the caller/orchestrator to forward to the runtime. |
| Archive | `disabled` | `archived` | Irreversible, terminal, read-only. Sets `archived_at` and `updated_at` atomically. No physical deletion. |

Every other transition, including repeated operations, is rejected with a domain error. Unknown Agent IDs are rejected. Archived Agents cannot be enabled, disabled, stopped, renamed, or have their configuration changed.

## Atomicity and concurrency

`AgentLifecycleService` uses a caller-owned SQLAlchemy Session and must run inside `Database.session_scope()`.

Each operation:
1. Loads the current persisted Agent state.
2. Checks the operation's required source state.
3. For Enable, captures the Agent `updated_at` version before validating the complete stored configuration through `AgentConfigurationService`.
4. Issues one conditional UPDATE requiring both the expected source status and that pre-validation `updated_at` version. A configuration or metadata write during validation therefore causes a conflict instead of enabling against a different version.
5. Changes status and `updated_at` together; Archive also sets `archived_at` to that same monotonic UTC timestamp.

The conditional update is the compare-and-set boundary. A concurrent metadata, configuration, or lifecycle write makes the observed timestamp stale and prevents this transition from overwriting it. The service never commits or closes the caller's Session. A rejected transition does not change status, configuration revision, or timestamps.

## Stop boundary

Phase 3 has no Execution or Worker tables and no runtime process manager. Stop therefore does not claim to terminate a process or to have delivered a cancellation signal. It atomically disables the Agent and returns `cancellation_requested=True`; the future Orchestrator/Worker integration must forward that request using the cooperative cancellation contract. Disable returns `cancellation_requested=False` and never requests cancellation. This preserves the domain distinction without inventing a runtime.

## Archive preconditions and future persistence

The Phase 3 schema contains no Task or Schedule tables, so no dependent Task or Schedule rows can exist in this implementation. Archive is therefore available only from `disabled`, and the current schema's lack of dependent records satisfies the empty-set finality/inactivity preconditions.

Before Task or Schedule admission is implemented in later phases, Archive must be extended to verify atomically that every owned Task is final and every associated Schedule is non-active. Those checks must share the transaction/locking boundary with the Archive status update. Archive never deletes Agent, configuration, Task, Schedule, or execution history.

## Persistence

No migration is required. The existing `agents` table already stores the lifecycle status, `updated_at`, and nullable `archived_at`; its database constraints already enforce the allowed stored statuses and the archived timestamp invariant.

## Security and scope

- Enable never grants permissions. Existing permissions and approval rules remain unchanged.
- Configuration validity is checked at Enable; a malformed or unsupported stored configuration blocks it.
- No credentials, secrets, or user data are introduced.
- No API endpoint, Scheduler, Worker, Execution, Task, Schedule, audit subsystem, or hard-delete operation is added.
