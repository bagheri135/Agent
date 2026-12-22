# Agent Configuration

**Status:** Implemented in the p3-config pull request; exact-head validation and merge are pending.  
**Scope:** Read and atomically replace the current configuration for one Agent, validate the complete schema-version-1 document, and enforce expected-revision compare-and-set. This task does not implement credential storage, permission approval/enforcement, provider integrations, or configuration history.

## Document contract

The persisted envelope is authoritative and separate from the JSON payload:

- `schema_version`: supported value is 1.
- `revision`: starts at 1 and increments exactly once for each accepted update.
- `updated_at`: UTC timestamp shared with the owning Agent's `updated_at`.

The payload contains only:

- `execution_mode`: `deterministic` (default), `model_assisted`, or `mixed`.
- `model_provider`: optional object with non-empty `provider` and `model` strings and optional object-valued `parameters`. Until provider-specific schemas are approved, parameter values are limited to numeric/boolean JSON values and nested arrays/objects; strings are rejected. It is forbidden for deterministic mode.
- `capabilities`: list of unique, non-empty identifiers; defaults to an empty list. Unknown identifiers grant nothing.
- `permissions`: defaults to an empty list. Non-empty grants are rejected until Phase 6 defines the grant schema and authorized approval path; configuration storage must not become a self-grant mechanism.
- `task_defaults`: optional overrides for `priority` (1–5), `max_attempts` (1–10), and `timeout_seconds` (1–86400). Defaults are omitted to preserve platform Task defaults.

Unknown keys, null values, invalid types, duplicate capabilities, invalid ranges, and raw-credential-shaped keys are rejected. Validation reports field paths and stable rule identifiers without echoing rejected values. No invalid field is silently dropped or coerced. Missing optional fields receive explicit defaults on write.

## Persistence API

`AgentConfigurationService` is bound to a caller-owned SQLAlchemy Session and must be used inside `Database.session_scope()`.

- `get_configuration(agent_id)`: returns the stored envelope and complete payload. It does not mutate timestamps or revision.
- `update_configuration(agent_id, expected_revision, document)`: validates the whole payload, then atomically replaces it only when the stored revision matches and the Agent is not archived. The new revision is exactly `expected_revision + 1`.
- Stale writes fail with `ConfigurationRevisionConflictError`; archived Agents fail with `ConfigurationReadOnlyError`; unknown Agent IDs use the Registry's `AgentNotFoundError`.

The implementation uses a conditional Agent-row update guarded by an EXISTS check on the expected configuration revision, followed by a conditional configuration-row update in the same transaction/savepoint. This serializes concurrent updates on the Agent row and prevents the Agent timestamp from committing without the matching configuration write, even if the caller catches a conflict inside its outer unit of work.

## Security and boundaries

- Provider parameter strings and credential-shaped parameter keys are rejected. This is a conservative input boundary, not general secret scanning; callers must never submit raw credential values in any field.
- No credential storage or secret resolution is introduced.
- Permission grants remain empty until Phase 6 defines their schema and authorized grant/approval path. The service does not grant or approve permissions.
- Configuration updates do not change Agent lifecycle state, Registry metadata, or Plugin lifecycle.
- Archived configurations remain readable but cannot be modified.
- No historical snapshots or revision high-water-mark recovery mechanism are added; restore reconciliation remains Phase 13 work.
