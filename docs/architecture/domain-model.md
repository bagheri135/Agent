# Domain Model

This document defines the conceptual boundaries of the Agent platform. It describes what each
core concept means, what it owns, how concepts relate, and how each concept changes over time.

This is a design document. It does not define database tables, classes, APIs, or migrations.
Concrete data models and persistence design belong to the phase that implements them. No
domain code exists in Phase 0 or Phase 1.

## Ownership boundaries at a glance

| Concept | Kind | Owns | Does not own |
| --- | --- | --- | --- |
| Agent | Persistent definition | Identity, configuration, capabilities, permissions | Running processes, task progress |
| Task | Logical work record | Input, expected output, priority, status, retry policy | Which process runs it, wall-clock timing |
| Schedule | Timing rule | When work is due, timezone, active or suspended state | Task content, execution results |
| Execution | Attempt record | One attempt of one task, timings, result, error, attempt number | Worker process state, schedule rules |
| Worker | Runtime process | Lease, heartbeat, concurrency slots, process health | Agent identity, persistent task definitions |
| Event | Immutable fact record | Identity, type and schema version, occurrence time, payload, provenance | Entity state, permissions, delivery |
| Message | Communication envelope | Sender, recipient, message kind, payload or event reference, correlation and causation fields | Entity state, truth of facts |
| Plugin | Extension package | Manifest, version, declared permissions, contributions | Core data, other plugins' permissions |

## Relationships

```text
                 defines              creates
  +--------+  (0..n tasks)   +------+  (0..1)   +----------+
  | Agent  |---------------->| Task |<----------| Schedule |
  +--------+                 +------+           +----------+
       ^                         |
       | assigned to             | has attempts (1..n)
       |                         v
       |                    +-----------+
       |                    | Execution |  one attempt of one task
       |                    +-----------+
       |                         ^
       | executes                | leased to and run by (0..1)
       |                         |
       |                    +--------+
       +--- referenced --- | Worker |  runtime process
                          +--------+
                               |
                               | loads enabled plugins
                               v
                          +--------+
                          | Plugin |  contributes capabilities and tools
                          +--------+
```

Text form:

- One **Agent** owns zero or more **Task** definitions.
- One **Schedule** creates zero or one **Task** per due occurrence, for one Agent.
- One **Task** has zero or more **Execution** attempts (a Task cancelled before any attempt starts has none).
- One **Execution** is run by at most one **Worker** at a time.
- One **Worker** runs zero or more **Execution** attempts at the same time, up to its
  concurrency limit.
- **Plugins** contribute capabilities and tools that Agents may use. A Plugin does not own
  tasks or executions.

Definitions, scheduled work, execution attempts, and runtime processes are distinct:

1. **Definition**: an Agent, a Task definition, or a Schedule is a stored record.
2. **Scheduled work**: a Schedule produces due work at points in time.
3. **Execution attempt**: an Execution records one try of one Task.
4. **Runtime process**: a Worker is a process that leases and runs Executions.

A Task can exist with no Execution (for example, waiting in the queue). An Execution can
finish while no Worker exists. A Worker can stop while a Task continues to exist.

## Agent

The persistent identity and configuration of an autonomous or deterministic software agent.

An Agent is a definition, not a process. This section is the normative contract for the
Agent entity (roadmap task `p2-agent`). It refines the Phase 0 boundary in ADR 0003 and
changes no accepted principle. It defines concepts only: no database table, ORM class, API
endpoint, or Agent Registry code exists because of this section.

### Responsibilities

- Represent a distinct actor with a stable identity and its own configuration.
- Hold the capabilities and permissions granted to that agent.
- Own its Task definitions and their default policies.
- Stay deterministic: an agent that runs routine jobs must work without a model provider.

### Identity and descriptive metadata

Every Agent has the following identity fields.

| Field | Meaning | Rules |
| --- | --- | --- |
| `agent_id` | Stable identifier of the definition | Required. Immutable. Globally unique. Never reused. |
| `name` | Human-readable label | Required. May change. Unique among non-archived agents. Not an identifier. |
| `description` | Optional free-text note | Optional. Default empty string. May change. |
| `status` | Lifecycle state | Required. One of `created`, `disabled`, `enabled`, `archived`. |
| `created_at` | Creation time | Required. UTC timestamp. Immutable. |
| `updated_at` | Last accepted change time | Required. UTC timestamp. Never decreases. |
| `archived_at` | Archive time | Present if and only if `status` is `archived`. UTC timestamp. Set atomically by Archive. Immutable once set. |

Identifier rules for `agent_id`:

- The identifier is an opaque UUID as defined in RFC 9562. The default generation is random
  UUID version 4. A different UUID version may be chosen in Phase 3 only with a documented
  decision; the rules below do not change.
- The canonical text form is 36 characters in lowercase hyphenated form. It is compared as an
  exact value, not by name or by position.
- It is generated once, when the definition is created. It is never derived from `name`,
  file paths, host names, configuration values, or database row order.
- It never changes for the life of the definition, including after rename, configuration
  change, disable, re-enable, archive, backup, restore, or migration to another machine.
- It is never reused, including after archive. Two definitions can never share an identifier.
- The identifier is a reference key, not a credential. Possession of `agent_id` grants no
  permission and is never used for authentication or authorization.

Metadata rules:

- `name` is trimmed of leading and trailing whitespace before validation and storage. It must
  contain between 1 and 100 characters, including at least one visible non-whitespace
  character. Control characters are rejected.
- Name uniqueness is case-insensitive after Unicode normalization form C (NFC) and
  whitespace trimming; the normalized form is the comparison key. Archived agents keep
  their stored name and do not block reuse of that name by a new agent. References in
  records, APIs, and logs always use `agent_id`, so a reused name cannot redirect work to
  another agent.
- Uniqueness is enforced atomically at the write, for both registration and rename: the
  check and the write are one atomic operation. Concurrent writes that claim the same
  normalized name cannot both succeed; one succeeds and the other is rejected with an
  explicit conflict error and changes nothing. A uniqueness check that runs separately from
  the write is not sufficient. The enforcement mechanism (for example a uniqueness
  constraint) is Phase 3 work.
- `description` is optional free text of at most 1000 characters. Its default is the empty
  string. It must not contain secrets.
- All stored timestamps are UTC. `updated_at` changes on every accepted change to the
  definition, its configuration, or its status. A rejected change does not change it.
- `name`, `description`, and `agent_id` must never contain credentials or secret values.

### Configuration

Each Agent owns exactly one current configuration document. Configuration is stored per agent
and is independent per agent: one agent's configuration never inherits from, shares, or
mutates another agent's configuration. Application settings (the `AGENT_*` environment
settings) are not part of an Agent configuration and do not change its meaning.

The configuration is structured data, not hard-coded source code. Its conceptual top-level
keys are:

| Key | Type | Rules and defaults |
| --- | --- | --- |
| `schema_version` | integer | Required. Format version of the configuration document. Currently `1`. |
| `revision` | integer | Required. Starts at `1` and increases by exactly `1` on each accepted configuration change. |
| `execution_mode` | enum | `deterministic`, `model_assisted`, or `mixed`. Default `deterministic`. |
| `model_provider` | object or absent | Optional model provider selection. Allowed only when `execution_mode` is `model_assisted` or `mixed`; forbidden for `deterministic`. Default absent. |
| `capabilities` | list | Selected tools and Plugin capabilities available to this Agent. Default empty list. No duplicates. This is per-Agent configuration, not a Plugin lifecycle state. |
| `permissions` | list | Explicit permission grants for the agent, following `security-model.md`. Default empty list. |
| `task_defaults` | object | Default policies applied to Tasks owned by this Agent. Default: no overrides. |

Key rules:

- `model_provider`, when present, names the provider and model and may contain non-secret
  parameters only. Provider selection and provider contracts belong to later phases; this
  contract fixes only the ownership and the secret rule. When no provider is configured, all
  non-model behavior must remain possible.
- `capabilities` lists identifiers. An identifier that is unknown when the agent is enabled
  grants nothing; capability resolution follows default deny. Capability selection never
  grants a permission by itself. A Plugin capability is available to an Agent only when the
  Plugin is globally `enabled`, the capability is in that Agent's `capabilities`, and the
  Agent's permissions allow it. A globally enabled Plugin does not automatically expose
  all its capabilities to every Agent. Removing a capability from one Agent's configuration
  deactivates that Plugin capability for that Agent only; it does not change the Plugin
  lifecycle state or affect other Agents. Re-enabling a Plugin does not restore
  capabilities previously removed from an Agent's configuration.
- `permissions` grants follow the permission tuple in `security-model.md`. Every grant must
  identify: the subject (the Agent it applies to), the action category, the target scope,
  the grant source (default policy, user grant, or temporary grant), the grant owner (the
  principal that owns and is accountable for the grant, as required by `security-model.md`),
  a reason, and an expiry when the grant is temporary. The default is the empty list, which
  denies all actions. The Agent owns its grants, but ownership gives no authority to
  self-grant: an Agent, a plugin acting for it, or a Worker cannot create, widen, renew, or
  approve a grant for itself. A grant that is unknown, incomplete, or cannot be interpreted
  is rejected and fails closed. Task `p2-plugin-contract` fixes the permission concepts and
  their separation into definition, grant, and enforcement; the full grant schema,
  validation, and enforcement belong to Phase 6 (`p6-permissions`, `p6-approval`) and Phase
  11 (`p11-permissions`, `p11-tests`).
- `task_defaults` is owned by the Agent. Its supported keys are `priority`, `max_attempts`,
  and `timeout_seconds`. Their value domains, platform defaults, and precedence are defined
  in `## Task` ("Priority", "Retry policy", and "Timeout"): `priority` is `1` to `5` with
  platform default `3`; `max_attempts` is the total number of Execution attempts allowed,
  including the first attempt, in the range `1` to `10` with platform default `3`; and
  `timeout_seconds` is the per-attempt active execution timeout, an integer `1` to `86400`
  seconds with platform default `300`. An absent key means that the platform default of the
  Task contract applies. Later changes to these defaults never change an existing Task.

Validation rules:

- Validation applies to the whole configuration document at once. It is all-or-nothing: an
  invalid document is rejected with a list of field paths and rule identifiers, no field is
  saved, and `revision` and `updated_at` do not change. Partial saves are forbidden.
- Unknown keys are rejected. Missing optional keys receive their documented default at write
  time. Null is not accepted as a synonym for a default or for an empty value.
- Allowed values are checked against the documented type, enum, and size limits. Duplicate
  entries in `capabilities` or `permissions` are rejected.
- A configuration that fails validation blocks enabling. Configuration is never validated by
  trimming or dropping invalid input silently.
- Error messages name the failed rule and field path. They must not echo stored values that
  could be sensitive.
- Defaults are applied and stored explicitly when the configuration is written. Reading a
  configuration never changes it and never changes `revision`.

Secrets rule:

- An Agent configuration and any Agent metadata must never contain a password, token, API
  key, private key, recovery code, or any raw credential value.
- A configuration may store at most a secret reference name where a later phase defines one.
  A reference name is not a secret value, and holding a reference grants no access. The
  `credential access` permission is denied by default (`security-model.md`).
- This task introduces no credential storage, no secret resolution, and no secret manager.
  Secret storage and resolution are separate later work.

Versioning rules:

- `schema_version` identifies the format of the configuration document. It starts at `1`.
  A stored value that is missing, unknown, or greater than the supported version is rejected,
  never guessed or loaded as a best effort. Moving a stored configuration to a newer
  `schema_version` requires explicit, approved upgrade code in a later phase.
- `revision` counts accepted configuration changes for one agent. It starts at `1` when the
  configuration is created, increases by exactly `1` for each accepted change, and is never
  decreased or reused. Status transitions do not change `revision`. Rejected writes do not
  change `revision`.
- A configuration write must state the `revision` it expects. The write is accepted only if
  one atomic compare-and-set confirms that the stored `revision` equals that value and the
  stored status is not `archived`, and in the same atomic operation stores the complete
  validated document, the incremented `revision`, and `updated_at`. Of two concurrent writes
  that expect the same `revision`, at most one succeeds; the other is rejected and changes
  nothing. If an Archive transition commits first, a configuration write that began earlier
  or read the agent earlier is rejected. The concrete mechanism (constraint, transaction
  isolation, lock, or fencing token) is Phase 3 work.
- `revision` values are never reused, including across backup and restore. Restoring an
  older snapshot must not make an earlier `revision` value valid again for an
  expected-revision write. A restore reconciles the restored `revision` with a recorded
  high-water mark of issued revisions for each `agent_id`; the effective value is at least
  that mark, and a writer whose expected `revision` is lower is rejected as stale. Storing
  the high-water mark and the restore procedure belong to Phase 13; the monotonic,
  never-reused guarantee is normative now.
- This contract does not require storing older revisions. A change history, when added, is
  audit history in a later phase.

### Lifecycle and states

The Agent definition has exactly four states:

| State | Meaning | Usability |
| --- | --- | --- |
| `created` | The definition is being constructed and is not yet stored. | Not usable. Initial state only. |
| `disabled` | The definition is stored and valid, but the agent must not receive new work. | Not usable for new assignments. |
| `enabled` | The agent may receive and run work within its permissions and policy. | Usable. |
| `archived` | Read-only historical record, hidden from active use. | Not usable. Final state. |

State transitions:

| From | To | Trigger | Preconditions |
| --- | --- | --- | --- |
| `created` | `disabled` | Registration accepted and the definition is stored | All identity rules and configuration validation pass; `agent_id` generated; normalized name is unique; all in one atomic operation |
| `disabled` | `enabled` | Enable | Stored configuration is valid for the current `schema_version` |
| `enabled` | `disabled` | Disable, or Stop (see below) | Agent is enabled; new work stops at this transition; Stop also requests cancellation |
| `disabled` | `archived` | Archive | Agent is disabled; every owned Task is in a final state; every associated Schedule is non-active; all in one atomic operation |

Every other transition is forbidden and explicitly rejected. This includes `enabled` to
`archived` (an enabled agent must be disabled before it can be archived), `created` to
`enabled`, `created` to `archived`, any transition from `archived`, any return to `created`,
and every transition from a state to itself.

Rules for each state:

- **`created` is a transient initial state.** It exists while a new definition is being built
  and validated. A successful registration moves it to `disabled` in the same atomic
  operation. A failed registration stores nothing. A stored agent is never observed in
  `created`. This refines the Phase 0 sketch `created -> disabled -> enabled -> archived`
  without removing any state.
- **`disabled`**: the agent receives no new Task assignments and no new Execution starts.
  Existing Tasks, Schedules, history, and configuration remain stored. Non-final Tasks wait
  and resume only after the agent is enabled again; a due Schedule occurrence for a disabled
  agent creates no Task (see `## Schedule`). Disabling is always allowed while enabled.
  Disable blocks new work only: Execution attempts already running are not cancelled and
  continue to completion under their own contract.
- **`enabled`**: Tasks owned by the agent may be assigned and dispatched, subject to the
  agent's permissions, the operation classification, and approval rules. Every assignment
  and every Execution start atomically verifies the current stored `enabled` status (see
  "Atomicity and fencing guarantees"). Enabling starts no process by itself; runtime
  processes are Workers, not Agents. Enabling grants no permission and bypasses no approval
  rule.
- **`archived`**: a terminal, irreversible, read-only state. Archive is allowed only when the
  agent is `disabled`, every owned Task is in a final state (`succeeded`, final `failed`, or
  `cancelled`), and every associated Schedule is non-active (suspended or archived; a
  completed one-time Schedule creates no more work). The precondition check and the change
  to `archived` happen in one atomic operation; if any precondition fails, the request is
  rejected and nothing changes. Archive never strands pending or queued Tasks, because it
  cannot succeed while any Task is not final. After archive, an agent can no longer be
  enabled or disabled, assigned Tasks, evaluated by Schedules, or modified in
  configuration; existing Task and Schedule records and all history are retained; the
  configuration is kept read-only; the name becomes available for a new agent. Reviving an
  archived agent is forbidden; a new definition with a new `agent_id` must be created
  instead.

The lifecycle of the definition is independent of any running process. No Agent Runtime is
implemented yet. No hard delete of an Agent definition exists in this domain model: archiving
is the end of the lifecycle, and execution history is never removed with an agent (see
`data-retention-and-recovery.md`). Any future physical deletion needs its own approved policy.

**Disable, Stop, and running work.** The Phase 3 roadmap item names the operations enable,
stop, disable, and archive. Two of them end dispatch for an enabled agent:

- **Disable** (`enabled -> disabled`) immediately prevents new Task assignments and new
  Execution starts. Running Execution attempts are not cancelled; they continue under the
  Execution lifecycle and their outcomes are recorded normally.
- **Stop** (`enabled -> disabled`) does what Disable does and also requests cooperative
  cancellation of Execution attempts that are running or waiting for this agent's Tasks,
  following the cancellation rules of the Execution contract: a cooperative signal and a
  bounded timeout before forced termination is considered. Stop does not promise an
  immediate stop. A running attempt can observe cancellation late or not at all before it
  finishes, and side effects already started are not undone. Its final state is recorded as
  `succeeded`, `failed`, or `cancelled`.

Both operations leave the agent in `disabled`; there is no separate `stopped` state. This
reconciliation is recorded for `p2-lifecycle` and `p3-lifecycle` review. The processes that
perform assignment, start, and cancellation belong to the Scheduler, Worker, and
Orchestrator phases; this contract fixes their domain guarantees only.

Invalid-state handling:

- A request whose source state or preconditions are not met is rejected with an explicit
  domain error that names the current state and the refused action. The stored definition,
  its configuration, `revision`, and `updated_at` remain unchanged.
- An unknown or missing stored status value is rejected. It is never read as `enabled` or
  `disabled`.
- A transition is one atomic operation. It verifies the expected current status and every
  precondition, then stores the new status and all required timestamps together. Two
  concurrent requests from the same source state cannot both succeed. If any check fails,
  the stored state, `revision`, and timestamps are unchanged.
- No automatic transition exists except `created -> disabled` at successful registration. The
  system never enables, disables, or archives an agent on its own.

### Atomicity and fencing guarantees

These guarantees are normative domain rules. The constraint, transaction, lock, or fencing
mechanism that implements them is chosen in Phase 3 and later phases; no SQL or schema is
defined here.

1. **Accepted changes are atomic.** A lifecycle transition stores the new status and every
   required timestamp (`updated_at`, and `archived_at` for Archive) in one atomic change. A
   configuration update stores the complete validated configuration, its incremented
   `revision`, and `updated_at` in one atomic change. A crash or a rejection leaves the
   complete previous state, including all timestamps and `revision`. No accepted change is
   observable without its timestamps.
2. **Configuration compare-and-set.** A configuration write is accepted only if one atomic
   operation confirms that the stored `revision` equals the expected `revision`, the stored
   status is not `archived`, and the new document is valid, and then stores the new state.
   Of two concurrent writes with the same expected `revision`, at most one succeeds. For a
   write racing with Archive, either the write commits before the Archive check or Archive
   commits first and the write is rejected; the write can never land after Archive.
3. **Lifecycle compare-and-set.** A lifecycle transition is accepted only if one atomic
   operation confirms the expected source status and all preconditions and then stores the
   new status. Of two concurrent transitions from the same source state, at most one
   succeeds.
4. **Fencing of new work.** A Task assignment and an Execution start must, in the same
   atomic operation that records the assignment or the start, verify that the current stored
   Agent status is `enabled`. A status value read earlier by a dispatcher, worker, or
   scheduler is not sufficient; the atomic verification decides. Once a Disable, Stop, or
   Archive transition commits, no new Task assignment or Execution start for that Agent can
   commit afterward. A stale read can never create or start work after the transition. The
   fencing mechanism belongs to the implementation phases (`p4`, `p5`).
5. **Schedules respect status.** The Scheduler records a Task for a due occurrence only when
   the Agent's current stored status is `enabled`, verified in the same atomic operation
   that records the Task. A due occurrence for a `disabled` or `archived` Agent creates no
   Task and does not accumulate a backlog; see `## Schedule`.
6. **Archive atomicity.** Archive verifies the disabled status, Task finality, and Schedule
   inactivity, then sets `archived`, `archived_at`, and `updated_at` in one atomic
   operation. No archived record can exist without a valid `archived_at`.

### Invariants

1. `agent_id` is present, valid, immutable, globally unique, and never reused.
2. `name` is present and unique among non-archived agents after normalization; uniqueness
   is enforced atomically with the write.
3. Every stored Agent has exactly one configuration.
4. A stored configuration always passes validation and carries the current supported
   `schema_version`.
5. `revision` is an integer of at least `1`, increases by exactly `1` on each accepted
   configuration change, and is never decreased or reused, including across backup and
   restore. Rejected writes and status transitions do not change it.
6. A stored Agent has status `disabled`, `enabled`, or `archived`; `created` is never stored.
7. An `enabled` Agent always has a valid configuration and a `disabled` or `enabled` history
   that followed the transition table only.
8. `archived` is terminal and read-only. `archived_at` is present if and only if status is
   `archived`; every archived record has a valid `archived_at`, and no other record has one.
9. Archive is possible only for a `disabled` Agent whose Tasks are all in final states and
   whose Schedules are all non-active.
10. Every accepted configuration update and lifecycle transition, with all its timestamps,
    is atomic. A rejected or failed change leaves the previous state complete.
11. A configuration write is accepted only with the expected current `revision` and a
    non-archived status.
12. Task assignment and Execution start atomically verify the current `enabled` status. No
    new assignment or start can commit after a Disable, Stop, or Archive transition commits.
13. A due Schedule occurrence creates a Task only when the current Agent status is
    `enabled`; suppressed occurrences do not form a backlog.
14. Every permission grant records its owner, grant source, reason, scope, and any expiry.
    An Agent cannot self-grant, and an unknown, incomplete, or uninterpretable grant denies.
15. No identity field, description, configuration value, or error message contains a secret.
16. Timestamps are UTC; `created_at` never changes; `updated_at` never decreases.
17. The Agent definition holds no runtime state: no process, lease, heartbeat, or task
    progress.

### Security implications

The local machine is the first trust boundary (ADR 0009). An Agent definition is data inside
that boundary; it is not a security principal by itself until Phase 6 permission enforcement
exists.

- Defining an agent and granting it permissions are separate decisions
  (`security-model.md`). Configuration contains explicit grants only; the default is no
  permission.
- Enabling an agent grants nothing. Every action still passes the permission and approval
  checks defined in `security-model.md`.
- Configuration changes that add or widen permissions or capabilities, and the Archive
  transition, require an explicit human decision, consistent with `security-model.md`. The
  local single-user operator is the human decision-maker: before the Phase 6 approval and
  audit mechanisms exist, an explicit operator request (a direct, deliberate action by the
  local user, never an automatic or agent-initiated change) is that decision, and Phase 3
  may implement configuration changes and Archive on that basis. When the Phase 6 approval
  and audit mechanisms exist, these changes must pass through them and be recorded in audit
  history. An Agent, a plugin, or a Worker can never perform them.
- Configuration validation fails closed: unknown keys, unknown values, and uninterpretable
  grants are rejected rather than ignored.
- Secrets are never placed in an Agent definition. A secret reference name is data, not a
  grant, and resolves only at the point of use in a later phase.
- Archiving is irreversible so that a removed agent cannot silently regain old permissions.
- No authentication exists yet in the local API. Therefore default local-first settings keep
  the API on the loopback address (`127.0.0.1`), and no management endpoint for agents exists
  yet.

### Domain concepts vs. future persistence and API

This contract fixes meaning and rules, not implementation:

- Deferred to Phase 3: tables, column types, indexes, how `agent_id` is stored, the
  mechanism that enforces atomic normalized-name uniqueness, status compare-and-set,
  expected-revision compare-and-set, and archive precondition checks, and transaction
  details.
- Deferred to the API phase: endpoint shapes, HTTP status codes, error payload format, and
  request and response schemas.
- Deferred to Phase 4 (Scheduler): the mechanism that suppresses Task creation for due
  occurrences of disabled or archived Agents.
- Deferred to Phase 5 (Runtime and Workers): the fencing mechanism for assignment and
  Execution start, and the cooperative cancellation used by Stop.
- Deferred to Phase 13 (backup and restore): storing and reconciling the revision
  high-water mark during restore.
- Deferred to later phases: permission-grant structure and validation (`p6-permissions`,
  `p11-permissions`), timeout
  enforcement, cancellation signaling, and grace period (`p5-timeout`), Worker
  implementation, leases, and heartbeats (`p5-workers`), Task type catalog and executable
  input/output schema validation implementation (`p5-runtime`), Task input, output,
  result, execution, and run-time storage (`p5-results`), error catalog and retryability
  classification (`p5-retry`), log emission and redaction enforcement (Phase 6 and Phase
  8), model provider contracts (Phase 9), secret storage (Phase 6), approval workflow and
  audit storage (Phase 6).
- This document does not fix the serialization encoding of the configuration at rest.

### Capabilities

- Run deterministic Python code paths.
- Call tools from the Tool Registry.
- Use model providers when configured.
- Receive tasks from a Schedule or from an explicit request.
- Send and receive messages through inter-agent messaging.

### Relationships

- **Task**: an Agent is the owner of its Tasks. Deleting an Agent definition must not silently
  destroy execution history.
- **Plugin**: an Agent may use only capabilities from globally enabled Plugins that the
  Agent's own `capabilities` configuration selects and its permissions allow. Capability
  selection is per-Agent configuration, not a Plugin lifecycle state.

### Agent vs. worker

An Agent is a stored definition: who the actor is and what it may do. A Worker is a runtime
process: where and when an execution attempt runs. Different agents can run on the same
worker, and one agent can have executions run by different workers over time. Worker identity
is never used to grant agent permissions, and agent identity is never used to avoid worker
resource limits.

## Task

A logical unit of work assigned to exactly one Agent. A Task is the durable definition of the
work, its policy, and its state. It is not an Execution: an Execution is one attempt to
perform a Task.

This section is the normative contract for the Task entity (roadmap task `p2-task`). It
refines the Phase 0 boundary in ADR 0003 and the Agent contract (`p2-agent`), and it completes
the Task-level defaults that the Agent configuration refers to. It changes no approved
Agent guarantee.

### Task identity, ownership, and metadata

| Field | Meaning | Rules |
| --- | --- | --- |
| `task_id` | Stable Task identifier | Required. System-generated RFC 9562 UUID (UUIDv4 default), canonical lowercase form. Immutable, globally unique, never reused, never supplied by a caller. |
| `agent_id` | Owning Agent | Required. Exactly one. Immutable. Must reference an existing Agent. |
| `task_type` | Task type identifier | Required. Namespaced stable identifier supplied by the Task type catalog. Immutable. |
| `task_type_version` | Version of the task type contract | Required. Positive integer starting at `1`. Immutable. Selects the input and output schemas. |
| `source` | Provenance | Required. Either `manual` or a Schedule occurrence (`schedule_id` and `scheduled_for`). Immutable after creation. |
| `priority` | Dispatch order value | Required. Integer `1` to `5`; see "Priority". Mutable only before execution starts. |
| `status` | Task state | Required. One of `pending`, `queued`, `running`, `succeeded`, `failed`, `cancelled`. |
| `input` | Structured input payload | Required. Validated structured data. Immutable from `queued` onward. |
| `output` | Structured result payload | Present if and only if `status` is `succeeded`. Absent otherwise. |
| `retry_policy` | Retry settings | Required. Resolved and stored at creation. Immutable for the whole life of the Task. |
| `timeout_seconds` | Effective per-attempt Execution timeout | Required. Integer `1` to `86400` seconds. Resolved at creation from the Task value, the Agent `task_defaults.timeout_seconds`, or the platform default `300`. Stored explicitly and immutable for the whole life of the Task. |
| `attempts_used` | Number of Execution attempts started | Integer, starts at `0`, never decreases. |
| `next_attempt_at` | Earliest allowed start of the next attempt | Present while a retry delay is pending in `queued`; UTC timestamp. Absent otherwise. |
| `queue_seq` | Queue order sequence number | Present while `queued`; assigned atomically when the Task enters `queued`; strictly increasing; no two queued Tasks share a value. |
| `created_at` | Creation time | Required. UTC. Immutable. |
| `updated_at` | Last accepted change time | Required. UTC. Never decreases. |

Rules:

- Ownership: a Task belongs to exactly one Agent, fixed at creation. A Task never changes
  owner.
- Creation requires the owning Agent's current stored status to be `enabled`, verified in
  the same atomic operation that stores the Task (consistent with the Agent fencing
  guarantees). Creating a Task for a `disabled` or `archived` Agent is rejected.
- A Task is data, not a security principal. It carries no permissions of its own. It can
  never expand, inherit extra, or bypass the permissions, approval rules, or status of its
  Agent. Every check during execution uses the owning Agent's current permissions and
  policy.
- `source` provenance:
  - `manual`: created by an explicit request. Two manual requests create two distinct Tasks.
    Manual creation has no client-supplied `task_id` and no external idempotency key in this
    contract.
  - `schedule`: created for one due Schedule occurrence. It carries the `schedule_id` and
    the occurrence time `scheduled_for` in UTC. The pair is unique per Schedule (see
    `## Schedule`, "Duplicate prevention").
- `source`, `agent_id`, `task_type`, `task_type_version`, `task_id`, and `created_at` are
  immutable after creation. Changing the task type, its version, or the owner requires a new
  Task.
- `task_type_version` defines both the input schema and the output schema. A breaking schema
  change requires a new `task_type_version`; within one version the schemas are fixed. The
  Task type catalog, the schema definition language, and the executable input/output
  schema validation implementation belong to `p5-runtime`; Task input, output, result, and
  run-time storage belong to `p5-results`. This contract fixes the validation behavior
  below.
- Status changes, priority changes, and payload amendments use the same atomicity model as
  the Agent contract: one atomic operation per accepted change, the complete previous state
  on any rejection or failure, and `updated_at` stored with the change.

### Input and output contract

Input and output are structured data only. They use the JSON-compatible value model (object,
array, string, number, boolean, null, composed without limit except the size limits below).
They never contain executable instructions, code, scripts, or a general-purpose command
field. What work to do is selected only by the registered `task_type` at its
`task_type_version`, never by data in the payload.

Validation rules (both input and output):

- The payload is validated in full against the schema of (`task_type`,
  `task_type_version`). Validation is all-or-nothing.
- Missing required fields are rejected. Optional fields may be absent; explicit `null` is a
  distinct value and is accepted only where the schema explicitly allows `null`. `null` is
  never a synonym for "absent" or "use default".
- Unknown fields are rejected (fail closed). No field is silently dropped, added, coerced,
  truncated, or reinterpreted.
- Values must match the declared type; type coercion is not performed. Duplicate object keys
  are rejected.
- Size limits: serialized Task `input` is at most 256 KiB and serialized Task `output` is at
  most 1 MiB (UTF-8 encoded). A result larger than the output limit must be stored as an
  artifact and referenced from the output by an artifact reference under the retention
  policy (`data-retention-and-recovery.md`). Narrower string-length or nesting limits may
  come from the schema of the task type.
- Validation failure returns a structured error with the failed rule and field path. It
  does not echo payload values that could be sensitive.
- A schema version that is unknown, missing, or not supported is rejected. The Task is never
  reinterpreted under a different schema version, and no payload field is discarded to make
  validation succeed.

Input availability and amendment:

- `input` is required at creation and must pass validation against the input schema.
- `input` is immutable from the moment the Task enters `queued` and for the rest of its
  life. Every Execution attempt of the Task, including every retry, uses this same immutable
  input.
- The only amendment boundary is `pending`: while a Task is `pending`, an authorized caller
  may replace `input` with a new complete payload. The replacement is validated in full; a
  rejected amendment leaves the previous input unchanged. After `queued`, no amendment
  exists; a different input needs a new Task.
- `task_type`, `task_type_version`, and schema validation of the stored input are
  re-confirmed when the Task moves from `pending` to `queued`.

Output availability:

- `succeeded`: the Task stores the `output` produced by the successful attempt, after the
  output passed validation against the output schema. This is the final result of the Task.
- `failed` and `cancelled`: the Task stores no `output`. Attempt error summaries remain on
  the Execution records.
- If an attempt produces a result that fails output validation, that attempt is recorded as
  failed with a non-retryable error kind (`output_invalid`), and the Task follows the
  non-retryable failure rule.

Secrets:

- Task metadata (`task_id`, `source`, `task_type`, and so on), `input`, `output`, and error
  messages must never contain a password, token, API key, private key, recovery code, or any
  raw credential value. A secret reference name may appear only where a later phase defines
  one; a reference name is data, not a grant.
- Validation cannot reliably detect secret-looking values, so this is a normative rule that
  all creators, task types, and interfaces must obey. Error reporting never echoes payload
  values.

### Task lifecycle and invariants

There are six states. Non-final states: `pending`, `queued`, `running`. Final states:
`succeeded`, `failed`, `cancelled`.

```text
  (create, valid) -> pending -> queued -> running -> succeeded
                       |          |          |-> queued (retry, delayed)
                       |          |          |-> failed (final)
                       |          |          |-> cancelled (cancel accepted; attempt ends)
                       |          |-> cancelled
                       |-> cancelled
```

State transitions:

| From | To | Trigger | Preconditions |
| --- | --- | --- | --- |
| (new Task) | `pending` | Creation accepted and the Task is stored | Agent currently `enabled` (atomic check); task type and version known; input, priority, and retry policy valid |
| `pending` | `queued` | Task declared ready (at creation when requested, or later) | Stored input re-validated; schema supported; no cancellation accepted |
| `pending` | `cancelled` | Cancellation accepted | None |
| `queued` | `running` | An Execution attempt starts for this Task | Agent currently `enabled`, verified atomically by the Agent fencing guarantee; no cancellation accepted; retry delay elapsed (`next_attempt_at` absent or not in the future) |
| `running` | `succeeded` | The active attempt succeeded and its result passed output validation | Validated output stored atomically with the state |
| `running` | `queued` | The active attempt failed with a retryable error kind and attempts remain | No cancellation accepted; `attempts_used < max_attempts`; `next_attempt_at` and a new `queue_seq` set atomically |
| `running` | `failed` | The active attempt failed | Non-retryable error kind, or `attempts_used = max_attempts`, or invalid output |
| `running` | `cancelled` | Cancellation was accepted and the active attempt reached a final state | Task stores no output |
| `queued` | `cancelled` | Cancellation accepted | No attempt active |

Every other transition is forbidden and explicitly rejected. This includes every transition
from a final state, every return to `pending`, `pending` to `running`, and every transition
from a state to itself. Terminal states are never reopened; repeating the work requires a
new Task.

Rules for each state:

- **Creation validation failure.** If any creation rule fails (Agent not `enabled`, unknown
  task type or version, invalid input, priority out of range, invalid retry policy),
  creation is rejected with a structured error. Nothing is stored, no Task state exists for
  the request, and no identifier is consumed.
- **`pending`**: the Task is stored but is not eligible for dispatch. No assignment and no
  Execution attempt may be created for it. Only here may `input` be amended and `priority`
  changed.
- **`queued`**: eligible for dispatch, with no active attempt. While the owning Agent is not
  `enabled`, the Task stays `queued` and no attempt starts (Agent rule; no hidden work). A
  retry delay blocks start before `next_attempt_at`. `queue_seq` is set when the Task enters
  `queued`, and again on each return from `running` to `queued`.
- **`running`**: exactly one Execution attempt is active for the Task. The Task stays
  `running` until that attempt ends. Accepting cancellation while `running` does not change
  the Task state by itself and does not start another attempt. When the active attempt ends,
  the Task becomes `cancelled` and stores no output, even if the attempt itself recorded
  success or failure. A cancellation request that arrives after the Task is already in a
  final state is rejected as an invalid transition.
- **`succeeded`**: final. The validated output is stored. No further attempt can start.
- **`failed`**: final. Attempts are exhausted or a non-retryable failure occurred. No
  output is stored; the error summary of the last Execution is the diagnostic record.
- **`cancelled`**: final. Cancellation was accepted for the Task by an authorized user or
  system action. An Agent Stop or another system action can be one cause; it is not the
  only cause. No output is stored.

Cancellation and Execution relationship:

- Accepting cancellation of a `queued` Task moves it directly to `cancelled`. Accepting
  cancellation of a `running` Task records the cancellation request and signals the active
  attempt through the cooperative cancellation rules of the Execution contract (signal and
  bounded timeout). The Execution contract owns the attempt's final state and timing; this
  contract owns the Task's final state. Running side effects do not stop instantly and are
  not undone.
- Cancelling a `pending` Task moves it directly to `cancelled`.

Task state vs. Execution attempt:

- A Task may have zero or more Execution attempts over its life. A Task cancelled while
  `pending` or `queued` has none. If an attempt has started, it has one or more distinct
  Execution records. `attempts_used` counts attempts started and never decreases. Attempt
  numbers start at `1` and equal the value of `attempts_used` after the increment, up to
  `max_attempts`.
- At most one Execution attempt is active at a time for one Task, and a Task is `running`
  exactly while one attempt is active.
- The Task holds logical state, policy, immutable input, final output, priority, and
  provenance. The Execution holds the attempt's lease, worker reference, timestamps, error
  summary, and outcome. The Task never stores lease, worker, or heartbeat fields.
- Every accepted Task transition is one atomic operation that verifies the expected current
  status and all preconditions and stores the new status, `updated_at`, and any related
  fields (output, `next_attempt_at`, `queue_seq`, `attempts_used`) together. A rejected or
  failed change leaves the complete previous Task state.

### Priority

- Priority is an integer with the exact domain `1` to `5`, where `1` is lowest, `3` is
  normal, and `5` is highest. Values outside this range, non-integers, and `null` are
  rejected. Priority is stored as an explicit integer.
- Default resolution at creation, from most specific to least specific:
  1. the explicit Task `priority`;
  2. the Agent's `task_defaults.priority`, when set;
  3. the platform default `3`.
  A more specific explicit value is never overridden. The resolved value is stored on the
  Task; a later change to Agent defaults does not change an existing Task.
- Ordering among ready `queued` Tasks: higher priority is dispatched first. Among Tasks of
  equal priority, the lower `queue_seq` is dispatched first (deterministic FIFO by queue
  entry order). `queue_seq` is unique, so no further tie-break is needed.
- Priority may be changed only while the Task is `pending` or `queued`, never while
  `running` or final. A change is explicit, needs the same authorization as modifying the
  Task, updates `updated_at`, and, for a `queued` Task, assigns a new `queue_seq` so the Task
  takes the back of its new priority band. Priority is never raised by the Task itself or
  by its Agent without an authorized operator action.
- Priority never bypasses permissions, human approval requirements, Agent status, concurrency
  limits, or safety policies.
- This contract defines no starvation-prevention guarantee. A continuous stream of
  higher-priority Tasks can delay lower-priority Tasks without a bound. Aging or another
  fairness policy requires an explicit later contract change.
- The concrete queue ordering and dispatch mechanism belong to the Scheduler and queue
  phase (`p4`); this contract does not depend on any queue library.

### Retry policy

A Task has one retry policy, resolved and stored at creation with these fields:

| Field | Meaning | Valid range | Platform default |
| --- | --- | --- | --- |
| `max_attempts` | Total Execution attempts allowed, including the first attempt | Integer `1` to `10` | `3` |
| `retry_base_delay_seconds` | Delay before the first retry | Integer `1` to `600` | `30` |
| `retry_max_delay_seconds` | Maximum delay between attempts | Integer, at least `retry_base_delay_seconds`, at most `86400` | `600` |

Count and precedence:

- `max_attempts` is the total number of Execution attempts allowed, including the initial
  attempt. Retries after the first attempt equal `max_attempts - 1`. A value of `1` means no
  retry.
- Resolution at creation, from most specific to least specific: the explicit Task
  `max_attempts`; then the Agent's `task_defaults.max_attempts`, when set; then the platform
  default `3`. A more specific explicit value is never overridden. The resolved values are
  stored explicitly in the Task `retry_policy`. Agent `task_defaults` defines `priority`,
  `max_attempts`, and `timeout_seconds`; the two delay fields always use the Task value
  or their platform default.
- The resolved `retry_max_delay_seconds` must be greater than or equal to the resolved
  `retry_base_delay_seconds`. The two platform defaults (`30` and `600`) satisfy this. If
  an explicit combination violates it (for example a base larger than the cap), the
  configuration is rejected atomically: nothing is stored, and the values are never
  silently clamped, rewritten, or reinterpreted.
- Later changes to Agent defaults never change an existing Task. The retry policy is fixed
  at creation and immutable for the whole life of the Task, including before execution
  begins. A different policy needs a new Task.
- `attempts_used` is incremented by `1` in the same atomic operation that starts an
  Execution attempt (`queued -> running`). It never exceeds `max_attempts`.

Retry eligibility and delay:

- After a failed attempt, a retry is allowed only when all of these hold: the error kind is
  classified as retryable; no cancellation was accepted for the Task; and
  `attempts_used < max_attempts`.
- If a retry is allowed, the Task returns to `queued` with a delay. For retry number `k`
  (`k = 1` is the first retry after the initial attempt, `1 <= k <= max_attempts - 1`):
  `delay_k = min(retry_base_delay_seconds * 2^(k-1), retry_max_delay_seconds)`, and
  `next_attempt_at = finished_at + delay_k` in UTC. The delay doubles per retry and is
  capped by `retry_max_delay_seconds`; it never exceeds `86400` seconds.
- **No jitter is used.** Delays are deterministic. Jitter must not be added without a
  contract change. Rationale: Agent runs on a single local machine, so herd protection
  across many hosts is not needed, and deterministic delays are easier to reason about and
  test.
- When the delay has elapsed, the Task is ready for dispatch again in `queued` state. It is
  the same Task with the same `task_id` and immutable input; no new Task and no backlog entry
  is created.
- If a retry becomes due while the owning Agent is `disabled`, no Execution attempt starts;
  the Task stays `queued` with no duplicate or hidden work. After the Agent is enabled again,
  the Task may start when its delay has elapsed. This preserves the Agent lifecycle and
  Schedule suppression rules.
- When a retryable attempt fails and `attempts_used = max_attempts`, the Task moves to
  `failed` (final): attempts are exhausted. A non-retryable error moves the Task to `failed`
  immediately, whatever attempts remain.

Error classes:

- Every failed Execution records an error kind (see `## Execution`). Each error kind has a
  fixed retryability classification: retryable (transient conditions such as a timeout, a
  temporary unavailability, or an expired lease) or non-retryable (permanent conditions).
  The error catalog and its retryability classification belong to `p5-retry`. An unknown
  or unlisted error kind is non-retryable (fail closed).
- These are always non-retryable: cancellation, invalid input or validation failure, unknown
  task type or schema version, permission denial, approval denial or missing approval,
  policy or safety denial, configuration error, and `output_invalid`.
- Cancelling a Task, invalid input, and policy failures are never retried automatically.

### Timeout

- Every Task has an effective `timeout_seconds`: the maximum active execution time of each
  Execution attempt. Valid range: integer `1` to `86400` seconds. Platform default: `300`.
- Resolution at creation, most specific first: an explicit Task `timeout_seconds`; then the
  Agent `task_defaults.timeout_seconds`, when set; then the platform default `300`. A more
  specific explicit value is never overridden. The resolved value is stored explicitly on
  the Task and is immutable for its whole life; later changes to Agent defaults never
  change an existing Task. An invalid explicit value is rejected atomically and is never
  silently clamped, rewritten, or replaced.
- Timeout excludes queue waiting and lease waiting. The per-attempt deadline is
  `timeout_at = started_at + timeout_seconds` of that Execution attempt, derived from the
  actual Execution start time, not from Task creation, queue entry, or lease acquisition.
  Each retry has its own `started_at` and its own deadline.
- A timeout is a policy limit and is distinct from cancellation requested by a user or
  system actor. Timing, grace period, and timeout outcome rules are in `## Execution`
  ("Timing and timeout policy").

### Idempotency and duplicate prevention

- `task_id` uniqueness is the primary Task identity rule: one identifier identifies one
  Task for its whole life, including all its retries and Execution attempts.
- Schedule occurrence uniqueness is a separate rule owned by `## Schedule`: the pair
  (`schedule_id`, `scheduled_for`) is unique, and one occurrence creates at most one Task.
  Recording the Task for an occurrence is atomic with the occurrence record; a repeated
  evaluation returns the existing Task or records the occurrence as suppressed, and never
  creates a second Task.
- Retries create new Execution attempts under the same Task; they never create duplicate
  Tasks.
- Manual Task creation has no external idempotency key in this contract: repeated manual
  requests create distinct Tasks. A general external idempotency API is not defined here.

### Relationship with executions

- A Task may have zero or more Execution attempts over its life. If an attempt has started,
  it has one or more distinct Execution records; each attempt is a separate record.
- Exactly zero or one Execution attempt is active at a time for one Task.
- A Task's final output exists only for `succeeded` and comes from its successful Execution.
  Failed and cancelled Tasks have no output. Execution history is retained append-only under
  ADR 0008 and `data-retention-and-recovery.md`, even after the Task reaches a final state.
- Execution result, error, timing, and timeout rules belong to `## Execution`
  (`p2-execution`); the Task stores the effective `timeout_seconds` resolved at creation.

### Boundaries deferred from this contract

- Phase 3: persistence, unique constraints, compare-and-set, atomic `queue_seq` allocation,
  and transaction mechanisms.
- Phase 4 (`p4`): queue ordering and dispatch mechanism; Task creation for Schedule
  occurrences.
- Phase 5: Task type catalog and executable input/output schema validation implementation
  (`p5-runtime`); Task input, output, result, execution, and run-time storage
  (`p5-results`); error catalog and retryability classification (`p5-retry`); dispatch
  fencing mechanism; Worker implementation, leases, and heartbeats (`p5-workers`); timeout
  enforcement and cooperative cancellation (`p5-timeout`).
- Phase 6: enforcement of permissions and approvals for Task creation, priority changes,
  input amendments, and audit records.
- API phase: endpoint shapes, status codes, and error payload format.

## Schedule

A time-based or recurring rule that determines when work should be created or dispatched.

### One-time schedules

- Fires once at a specified time for one Agent.
- Creates at most one Task, then becomes completed after its single occurrence is
  consumed under the missed-occurrence and Agent boundary rules, unless suspended or
  rescheduled.

### Recurring schedules

- Fire repeatedly, at minute-level granularity or slower (for example, fixed interval or
  calendar rule).
- Each due time is a distinct **occurrence** identified by the schedule ID and the scheduled
  time.
- Each occurrence creates at most one Task.

### Timezone handling

- A Schedule stores an explicit IANA timezone for recurrence rules.
- Stored times are UTC; occurrence times are calculated in the schedule's timezone.
- Daylight-saving transitions are resolved by an explicit documented rule rather than by local
  system time. The exact rule is a future design decision.

### Activation and suspension

```text
  created -> active -> suspended -> active
                 \-> completed (one-time) or archived
```

The Schedule lifecycle has five states. `created` is transient while creation is validated;
a stored Schedule has state `active`, `suspended`, `completed`, or `archived`.

| State | Meaning | Stored? | Terminal? |
| --- | --- | --- | --- |
| `created` | The definition is being constructed and validated. | No | No; moves to `active` in the same atomic operation as successful creation. |
| `active` | Due occurrences are evaluated and may create Tasks under the Agent status rule. | Yes | No |
| `suspended` | Occurrences are not evaluated and no new Tasks are created; the definition is kept. | Yes | No |
| `completed` | A one-time Schedule has consumed its only occurrence. No more Tasks are created. | Yes | Terminal for firing and reopening; only Archive may follow. |
| `archived` | Kept for history and no longer evaluated. | Yes | Yes; no transition out. |

State transitions:

| From | To | Trigger | Preconditions | Effects |
| --- | --- | --- | --- | --- |
| (new Schedule) | `created` | Creation request accepted for validation | Owning Agent exists and is not `archived`; schedule definition is valid | No stored Schedule exists until the same atomic creation commits `active` |
| `created` | `active` | Successful creation, in the same atomic operation as validation | All creation validation passes; owning Agent is not `archived` | The Schedule is stored as `active`; no Task is created by creation itself |
| `active` | `suspended` | Suspension accepted | Schedule is `active` | Future occurrences create no Tasks; existing Tasks are not cancelled or changed |
| `suspended` | `active` | Activation accepted | Schedule is `suspended`; owning Agent is not `archived` | Future occurrences are evaluated again; no backlog is created for suspended or missed occurrences |
| `active` | `completed` | The only occurrence of a one-time Schedule is consumed | Schedule is one-time and `active`; its single scheduled occurrence is consumed: a Task was created under the Agent status rule, or the occurrence was recorded as suppressed because the Agent was not `enabled`, or a scheduler-downtime missed occurrence was resolved under the per-Schedule policy (recorded as skipped, or run once on recovery after the Agent is enabled), and no recovery decision is still pending | No further occurrence is evaluated; existing Tasks are not changed |
| `active` | `archived` | Archive accepted | Schedule is `active` | Kept for history; no future occurrence creates a Task; existing Tasks are not changed |
| `suspended` | `archived` | Archive accepted | Schedule is `suspended` | Kept for history; no future occurrence creates a Task; existing Tasks are not changed |
| `completed` | `archived` | Archive accepted | Schedule is `completed` | Kept for history; the completed result is preserved |

Every other transition is forbidden and explicitly rejected. This includes every transition
from `archived`, every transition from `completed` except `completed -> archived`, any
return to `created`, `created -> suspended`, `created -> completed`, `created -> archived`,
and every transition from a state to itself.

Rules for Schedule transitions:

- **Archived Agent makes Schedules read-only.** No Schedule transition is accepted while
  its owning Agent is `archived`. Existing Schedule records of an archived Agent are kept
  read-only for history; an active Schedule must therefore be suspended or archived before
  Agent Archive can commit.
- **Creation is atomic with validation.** `created` is never observed as a stored state. A
  failed creation stores nothing, creates no occurrence, and consumes no Schedule identity.
  Creation is allowed while the owning Agent is `disabled`; occurrences are suppressed by
  the Agent boundary rule until the Agent is `enabled`. Creation for an `archived` Agent is
  rejected.
- **One-time completion.** A one-time Schedule enters `completed` only after its single
  scheduled occurrence has been consumed as described in the transition table. Suspending
  the Schedule before that occurrence keeps it `suspended`; it does not complete without
  handling the occurrence. A scheduler-downtime missed occurrence with the skip policy
  ends in `completed` after the skip is recorded. A scheduler-downtime missed occurrence
  with the run-once-on-recovery policy keeps the Schedule `active` while recovery is
  pending; when recovery runs with the owning Agent `enabled`, at most one Task is created
  and the Schedule then completes. If the owning Agent is `disabled` or `archived` when
  recovery would run, the Agent boundary rule wins: the occurrence is recorded as
  suppressed, no Task is created, it is never replayed later, and the Schedule then
  completes. The Schedule is never completed while a recovery decision is still pending.
- **Agent suppression takes precedence over recovery.** An occurrence suppressed because
  the owning Agent is `disabled` or `archived` is never converted into a recovery Task,
  even when the per-Schedule missed-occurrence policy is run once on recovery. It is
  recorded as suppressed, no backlog forms, and enabling the Agent again does not replay
  it. Run once on recovery applies only to occurrences missed while the scheduler was
  down, and only when the Agent is `enabled` when recovery runs.
- **Rescheduling.** Rescheduling before the single occurrence of a one-time Schedule is
  consumed changes the future occurrence plan and is not a lifecycle state transition; it
  is not allowed to reopen `completed` or `archived`. The detailed rescheduling rules are
  outside this lifecycle contract and deferred to the scheduling phase.
- **Archive is terminal.** Archive is allowed from any stored non-archived state and does
  not cancel or alter existing Tasks. Once Archive commits, future due occurrences create
  no Tasks. Occurrence Task creation and Schedule Archive are independent commits: an
  occurrence whose Task creation commits before Archive does not change the Schedule
  state, so it does not prevent a later `active -> archived` commit from succeeding; the
  earlier Task stays subject to its own lifecycle. Task creation verifies atomically that
  the Schedule is still `active` and the owning Agent is `enabled`. If Archive commits
  first, every occurrence that has not yet committed its Task creation is suppressed and
  creates no Task. Occurrence uniqueness by `(schedule_id, scheduled_for)` is preserved:
  at most one Task exists per occurrence, and Archive neither recreates nor removes a Task
  whose creation already committed.
- **Repeated requests.** Activating an `active` Schedule, suspending a `suspended` Schedule,
  or archiving an `archived` Schedule is a forbidden self-transition and is rejected with
  no state change. Repeated evaluation of the same occurrence is not a lifecycle
  transition; it is idempotent under the occurrence-uniqueness rule below.

Operational rules:

- **Active**: due occurrences create Tasks, but only under the Agent status rule below.
- **Suspended**: no new Tasks are created; state is kept; activation resumes future
  occurrences without creating backlog tasks unless explicitly requested.
- **Archived**: kept for history and no longer evaluated.
- **Agent boundary**: a due occurrence creates a Task only when its Agent's current stored
  status is `enabled`, verified atomically when the Task is recorded. For a `disabled` or
  `archived` Agent, the Scheduler suppresses Task creation for every due occurrence: the
  occurrence is recorded as suppressed, no Task is created, nothing is queued for later, and
  no backlog accumulates. Re-enabling an Agent resumes future due occurrences only. When an
  Agent is archived, no future Schedule-created work exists for it; all its Schedules must
  already be non-active before Archive can succeed (see `## Agent`).

### Missed executions

- If the scheduler was down when an occurrence was due, the missed occurrence is recorded as
  missed.
- Default handling: do not run missed occurrences automatically. The policy per Schedule is:
  skip, or run once on recovery. Never silently run a burst of all missed occurrences.
- Every skipped or coalesced occurrence is recorded for audit.
- The same policy covers occurrences suppressed because the Agent was `disabled` or
  `archived`: they are recorded, not replayed as a batch when the Agent is enabled again,
  and no backlog is formed. Agent suppression takes precedence over run once on recovery;
  such an occurrence is never turned into a Task on recovery. Run once on recovery
  applies only to occurrences missed because the scheduler was down, and only when the
  owning Agent is `enabled` when recovery runs.

### Duplicate prevention

- The pair (schedule ID, scheduled occurrence time) is unique. Creating a Task for an
  occurrence is idempotent; a repeated evaluation of the same occurrence must not create a
  second Task.
- Duplicate prevention survives restarts because it is stored, not held only in memory.
- This occurrence rule is separate from Task `task_id` uniqueness. It creates at most one
  Task per occurrence; retries of that Task create new Execution attempts, never new Tasks
  (see `## Task`, "Idempotency and duplicate prevention").

## Execution

One attempt to perform one Task. An Execution is created when a Task starts an attempt and
records that attempt's state, timing, result, or error. It is not the Task: the Task owns
the logical work, immutable input, retry policy, final state, and final output; the
Execution owns one attempt.

This section is the normative contract for the Execution entity (roadmap task
`p2-execution`). It refines ADR 0003 and aligns with the approved Agent (`p2-agent`) and
Task (`p2-task`) contracts. No table, ORM class, API endpoint, or runtime exists because of
this section.

### Identity and ownership

| Field | Meaning | Rules |
| --- | --- | --- |
| `execution_id` | Stable Execution identifier | Required. System-generated RFC 9562 UUID (UUIDv4 default), canonical lowercase form. Immutable, globally unique, never reused. |
| `task_id` | Owning Task | Required. Exactly one Task. Immutable. |
| `attempt_number` | Number of this attempt within the Task | Required. Integer starting at `1`. Unique within its Task. Equals the Task `attempts_used` value after its increment. Immutable. |
| `state` | Lifecycle state | Required. One of `created`, `leased`, `running`, `succeeded`, `failed`, `cancelled`. |
| `worker_id` | Worker running the attempt | Absent in `created`. Set once at the first lease. Never changes after it is set. |
| `created_at` | Creation time | Required. UTC. Immutable. |
| `leased_at` | Time of the first lease | Present from `leased` onward. UTC. Immutable once set. |
| `started_at` | Time the attempt started running | Present from `running` onward. UTC. Immutable once set. |
| `last_heartbeat_at` | Time of the last accepted heartbeat | Present while `leased` or `running`. UTC. Updated only by accepted lease renewals. Not updated after a final state. |
| `lease_expires_at` | Current lease expiry time | Present while `leased` or `running`. UTC. Updated only by accepted lease renewals. Not updated after a final state. |
| `timeout_at` | Timeout deadline | Present from `running` onward. Equal to `started_at + timeout_seconds`. UTC. Immutable once set. |
| `cancellation_requested_at`, `cancellation_requested_by` | Cancellation metadata | Present once cancellation is accepted and applied to this attempt. UTC and actor reference. Not an error. |
| `finished_at` | Finalization time | Present for `succeeded`, `failed`, and `cancelled`. UTC. Set atomically with the final state. Immutable. |
| `result` | Structured result | Present if and only if `state` is `succeeded`. |
| `error` | Error record | Present if and only if `state` is `failed`. |

Rules and invariants:

1. An Execution belongs to exactly one Task; `task_id` never changes.
2. `attempt_number` is unique within its Task, starts at `1`, and increases by `1` for each
   new attempt. An attempt number is never reused for the same Task. A retry creates a new
   Execution record with the next attempt number; an old attempt is never reopened.
3. A Task has at most one active (non-final) Execution at a time. A new Execution is created
   only by the Task transition `queued -> running` under the Task contract; an Execution
   never creates another Execution and never creates a new attempt for its Task.
4. The Execution owns the authoritative outcome of its attempt. The Task owns the final
   output and the decision whether another attempt is allowed.
5. Final states are immutable. Once `succeeded`, `failed`, or `cancelled` is committed, no
   later transition exists and the outcome is never rewritten. Execution history is
   append-only under ADR 0008 and `data-retention-and-recovery.md`.
6. `succeeded` exists only after output validation passed. `failed` has exactly one
   authoritative error record. `cancelled` has no result and no error-kind failure; it
   carries cancellation metadata.
7. `worker_id` is assigned once and never changes. One Execution is run by at most one
   Worker; a Worker never takes over another Worker's in-flight attempt.
8. Every transition is one atomic compare-and-set that verifies the expected current state
   (and, for worker-driven transitions, the current lease ownership). A stale Worker cannot
   apply a transition after its lease expired, after the timeout deadline, or after any
   final state was recorded.
9. All timestamps are UTC and never decrease: `created_at <= leased_at <= started_at <=
   finished_at` where the fields are present. `last_heartbeat_at` is never later than
   `finished_at`.

### Execution lifecycle and transitions

There are six states. Non-final states: `created`, `leased`, `running`. Final states:
`succeeded`, `failed`, `cancelled`.

`expired` is not a state. Lease expiry is an event: when a lease is not renewed before
`lease_expires_at`, the system moves a `leased` or `running` Execution to the final state
`failed` with error kind `lease_expired`. This avoids an ambiguous "expired" value that
could be read as both an intermediate condition and a final outcome.

```text
  (Task queued -> running) -> created -> leased -> running -> succeeded
                                |         |          |-> failed (worker error, output_invalid,
                                |         |          |           timeout, lease_expired)
                                |         |          |-> cancelled (cancellation ends the attempt)
                                |         |-> failed (lease_expired)
                                |         |-> cancelled (cancellation accepted before start)
                                |-> cancelled (cancellation accepted before a lease)
```

State transitions:

| From | To | Trigger | Preconditions | Final? | Fields written |
| --- | --- | --- | --- | --- | --- |
| (new attempt) | `created` | Task transition `queued -> running` starts a new attempt | Task contract preconditions hold (Agent currently `enabled` verified atomically, Task `queued`, no cancellation accepted, retry delay elapsed, `attempts_used < max_attempts`); `attempts_used` is incremented in the same atomic operation | No | `execution_id`, `task_id`, `attempt_number`, `state`, `created_at` |
| `created` | `leased` | A Worker acquires the attempt and receives a lease | Worker is eligible (capacity and task type); no cancellation accepted for the Task | No | `worker_id`, `leased_at`, `lease_expires_at`, `last_heartbeat_at` (= `leased_at`), `state` |
| `created` | `cancelled` | Cancellation is accepted before any lease | Cancellation accepted for the Task | Yes | `state`, `finished_at`, cancellation metadata |
| `leased` | `running` | The lease-holding Worker starts the attempt | Lease is current and held by this `worker_id`; no cancellation accepted; owning Agent is currently `enabled`, verified atomically by the Agent fencing guarantee | No | `started_at`, `timeout_at` (= `started_at + timeout_seconds`), `last_heartbeat_at`, `state` |
| `leased` | `failed` | The system detects that `lease_expires_at` has passed before the attempt starts | Lease not renewed or started before expiry | Yes | `state`, `finished_at`, error record with error kind `lease_expired` |
| `leased` | `cancelled` | Cancellation accepted while leased | Cancellation accepted for the Task | Yes | `state`, `finished_at`, cancellation metadata |
| `running` | `succeeded` | The lease-holding Worker reports completion and the result passes output validation | Attempt active; lease current; deadline not passed; validation passes; the Task `running -> succeeded` commit stores the Task output in the same atomic operation | Yes | `state`, `result`, `finished_at` |
| `running` | `failed` | A Worker reports failure; or the reported result fails output validation (`output_invalid`); or `timeout_at` is reached (`timeout`); or `lease_expires_at` passes (`lease_expired`) | Attempt active; for a Worker report, lease current and deadline not passed; for a system trigger, the deadline or lease expiry has passed | Yes | `state`, `finished_at`, error record |
| `running` | `cancelled` | Cancellation accepted for the Task ends the attempt (Worker stops or acknowledges the cooperative signal, or the grace period ends and forced termination is applied) | Cancellation accepted; the attempt did not commit `succeeded` or `failed` first | Yes | `state`, `finished_at`, cancellation metadata |

Every other transition is forbidden and explicitly rejected. This includes:

- `created` to `running`, `succeeded`, or `failed` (an attempt must be leased before it can
  start; expiry does not apply before a lease exists).
- `leased` to `succeeded`, or any return from `running` to `leased` or `created`.
- Any transition to or from an `expired` state (no such state exists).
- Any transition from `succeeded`, `failed`, or `cancelled`, including a late Worker result,
  a late failure report, a heartbeat, or a log entry from a stale Worker.
- Any worker-driven transition applied by a Worker other than the current lease holder, or
  after the lease expired, the timeout deadline passed, or the attempt reached a final
  state.
- Any transition from a state to itself.

Rules and precedence:

- A Worker success or failure report that arrives after `timeout_at` or `lease_expires_at`
  is rejected. The system records the final state (`timeout` or `lease_expired`) instead;
  the late result never becomes a Task output and never marks an attempt successful.
- When triggers race, only the first atomic commit wins. If the timeout deadline and the
  lease expiry are both already passed at detection time and no final state exists,
  `timeout` is recorded (deterministic rule).
- A lease expiry never produces `succeeded`. Cancellation never produces `succeeded` in the
  Task; see the cancellation rules below.
- When cancellation was accepted for a `running` attempt and the Worker independently
  commits `succeeded` or `failed` before the cancellation ends the attempt, the Execution
  records that actual outcome. The Task still becomes `cancelled` with no output under the
  Task contract, and the result is not used as Task output.

### Timing and timeout policy

All timestamps and durations are UTC.

| Field or interval | Meaning |
| --- | --- |
| `created_at` | When the attempt record was created by Task `queued -> running`. |
| `leased_at` | When the first Worker lease was granted. |
| `started_at` | When the Worker started running the attempt. |
| `last_heartbeat_at` | When the last accepted Worker heartbeat renewed this lease was recorded. |
| `lease_expires_at` | Current lease expiry; set at lease grant to `leased_at + lease_duration` and renewed by accepted Worker heartbeats to heartbeat time plus `lease_duration`. |
| `timeout_at` | Fixed deadline `started_at + timeout_seconds` of this attempt. |
| `finished_at` | When the final state was committed. |
| Queue waiting | Time the Task waited in `queued` before this attempt started. It belongs to the Task, not to the attempt, and is never reported as execution duration. |
| Lease waiting | `created_at` to `leased_at`, plus `leased_at` to `started_at`. Part of the total attempt lifetime, not active execution time. |
| Active execution duration | `finished_at - started_at` for an attempt that reached `running` and then a final state. While running, elapsed time so far is `now - started_at`. This is the execution duration. |
| Total attempt lifetime | `finished_at - created_at`; includes lease waiting and active execution. |

Timeout settings:

- Canonical setting name: `timeout_seconds`. Valid range: integer `1` to `86400` seconds.
  Platform default: `300` seconds. Agent override key: `task_defaults.timeout_seconds`.
- Resolution at Task creation, most specific first: an explicit Task `timeout_seconds`; then
  the Agent `task_defaults.timeout_seconds`, when set; then the platform default `300`. A
  more specific explicit value is never overridden. The resolved value is stored explicitly
  on the Task and is immutable for its whole life.
- Later changes to Agent defaults never change an existing Task. An invalid explicit value
  is rejected atomically and is never silently clamped, rewritten, or replaced.
- The deadline is per attempt: `timeout_at = started_at + timeout_seconds`. It is derived
  from the actual Execution start time, never from Task creation, queue entry, or lease
  acquisition. Each retry gets its own `started_at` and its own deadline.
- A timeout is a policy limit. It is distinct from cancellation requested by a user or
  system actor.

Timeout behavior:

- When `timeout_at` is reached and the attempt is not final, the system ends the attempt.
  It sends a cooperative cancellation signal and allows a bounded grace period before
  forced termination is considered. If the Worker commits a final outcome before the
  system does, the earlier commit wins; otherwise the final state is `failed` with error
  kind `timeout`. A timeout never becomes `succeeded`, and no result is stored.
- Grace period: a finite, bounded runtime setting of at most `300` seconds. Its setting
  name, default, and enforcement belong to `p5-timeout`. The final outcome is recorded no
  later than `timeout_at + grace period` when the attempt does not end earlier.
- Forced termination does not promise instantaneous stop, does not roll back side effects,
  and is a reliability control, not a security boundary. A Python thread or a separate
  process is not a secure sandbox (ADR 0007 and `security-model.md`).
- Timeout and lease expiry are different triggers. A timeout can occur while the lease and
  Worker heartbeats are healthy but the attempt runs too long. Lease expiry occurs when an
  Execution lease is not renewed before its `lease_expires_at` (the Worker stopped renewing
  that Execution's lease or stopped sending Worker heartbeats). A single Execution lease
  expiry does not mark the Worker `lost`; the Worker becomes `lost` only when its Worker
  heartbeat stops under the Worker contract. Both are system-detected final `failed`
  outcomes with their own error kind, and neither can mark an attempt successful.

### Result contract

- A result exists only for a `succeeded` Execution. Failed and cancelled attempts have no
  result; `failed` carries an error record and `cancelled` carries cancellation metadata.
- The Worker-submitted result is validated in full against the output schema of the Task
  `task_type` and `task_type_version` under the Task output contract (unknown fields
  rejected, no coercion, no truncation, no reinterpretation). The result is not treated as
  successful until validation passes.
- A result that fails validation ends the attempt as `failed` with the non-retryable error
  kind `output_invalid`. No partial result is stored. This preserves the approved Task rule.
- The structured result uses the JSON-compatible value model and the existing Task output
  size limit of `1 MiB` UTF-8 encoded. A larger result is stored as an artifact and
  referenced from the output by an artifact reference under
  `data-retention-and-recovery.md`. No larger limit and no new storage mechanism are
  introduced here.
- The Execution result becomes the Task final output only through the atomic Task
  transition `running -> succeeded`, which stores the validated output with the Task state.
  If that commit does not happen, the result is not a Task output.
- Results, artifacts, and any reference text must never contain passwords, tokens, API
  keys, private keys, recovery codes, or raw credential values (see `## Task`, Secrets).
- Storing executions, results, and artifact references is implemented by `p5-results`
  under the retention policy. No table, blob storage, or serialization code is designed
  here.

### Logs and diagnostics

An Execution log entry is one structured, append-only diagnostic record about one attempt.
Logs are supporting diagnostics; they are not the authoritative outcome and never replace
Execution or Task state.

Conceptual entry fields:

- `timestamp`: UTC time the entry was produced or accepted.
- `level`: one of `debug`, `info`, `warning`, `error`.
- `message`: short, human-readable, safe text.
- `execution_id`, `task_id`, and `attempt_number`.
- `worker_id` when a Worker is known for the attempt.
- Optional event label, error kind, and diagnostic reference.
- `sequence`: an integer that increases by `1` per accepted entry within one Execution.

Rules:

- Ordering: entries of one Execution are ordered by `sequence`. Timestamps are UTC. When
  entries come from more than one component, ordering across components is by timestamp
  and is best effort; only `sequence` is authoritative per Execution.
- Entries are append-only. An accepted entry is never edited or deleted individually.
  Retention and archival follow `data-retention-and-recovery.md`. Deletion is an explicit,
  approved operation under the retention policy, never automatic.
- Entries are accepted only while the Execution is non-final, from its current lease holder
  or from the system. A stale Worker log entry that arrives after the final state is not
  attached to the authoritative Execution log.
- A diagnostic reference is an opaque pointer to stored diagnostic material (for example a
  log range or a trace). It must be safe to store and must not contain secrets. An error
  record may reference it; the storage mechanism belongs to `p5-results` and is not fixed
  here.
- Security: logs, log messages, and diagnostics must never contain passwords, tokens, API
  keys, private keys, recovery codes, or raw credential values. They must not echo
  sensitive Task input or output values, secret reference values, or personal data beyond
  what a safe diagnostic needs. A redaction layer is required by the security and
  retention policies, but no redaction mechanism exists yet; the redaction layer is
  implemented in a later phase.
- This contract does not choose a logging backend, log format, rotation, or storage
  limits. Log emission belongs to the runtime and Worker phases (`p5-runtime`,
  `p5-workers`); storage belongs to `p5-results`; presentation belongs to Phase 8
  (monitoring and observability).

### Error contract

An Execution error is recorded as one conceptual error record:

| Field | Meaning |
| --- | --- |
| `error_kind` | Stable identifier of the failure cause. Values come from the error catalog owned by `p5-retry`. |
| `message` | Short, human-readable, safe message. Bounded and free of secrets and raw payload values. |
| `diagnostic_ref` | Optional opaque reference to stored diagnostics. |
| `occurred_at` | UTC time the failure was detected. |
| `execution_id`, `task_id`, `attempt_number` | Provenance of the failed attempt. |
| `source` | Who determined the failure: `worker_reported`, `system_detected`, or `validation`. |

Rules:

- A `failed` Execution has exactly one authoritative error record, stored atomically with
  the final state. A `succeeded` or `cancelled` Execution has none.
- Non-final diagnostic events (warnings, a Worker-reported error that does not end the
  attempt) are log entries, not error records. They do not change the outcome.
- Retryability is a fixed classification of each error kind. The authoritative error
  catalog and its retryability classification belong to `p5-retry`; this contract does not
  create a competing catalog. An unknown or unlisted error kind is non-retryable (fail
  closed).
- Consistent with the Task contract: `timeout` and `lease_expired` are transient error
  kinds; the classification recorded by `p5-retry` must keep them retryable unless a later
  approved contract change says otherwise. These are always non-retryable: cancellation
  (recorded as `cancelled`, not as an error kind), invalid input or validation failure,
  unknown task type or schema version, permission denial, approval denial or missing
  approval, policy or safety denial, configuration error, and `output_invalid`.
- Error messages and error records never contain secrets or echo sensitive payload values
  (see `## Task`, Input and output contract).

### Retry, cancellation, and fencing

- The Execution records one attempt and its outcome. The Task decides whether another
  attempt is allowed under its immutable retry policy and delay formula; the formula and
  values (`max_attempts` `1` to `10` default `3`, exponential delay, no jitter) are not
  changed by this contract.
- An Execution never starts a retry, never creates another Execution, and never exceeds
  the Task `max_attempts`. Each retry is a new Execution with the next `attempt_number`.
- Accepted Task cancellation prevents a new retry. Cancellation, timeout, and lease expiry
  remain distinct: cancellation is an explicit user or system request and never retried;
  timeout and `lease_expired` are system-detected failures classified by `p5-retry`.
- Agent Stop keeps its approved meaning (`## Agent`): it requests cooperative cancellation
  of running or waiting attempts and leaves the Agent `disabled`. A cancellation request
  never implies rollback of external side effects, and a Worker that already caused side
  effects must not assume they are undone.
- A late Worker result or failure report after cancellation, timeout, or lease expiry
  cannot overwrite the authoritative final outcome: the transition is rejected atomically
  and the stored final state, timestamps, result, and error remain unchanged. The mechanism
  that enforces this fencing belongs to `p5-workers` and Phase 3 persistence.
- Cooperative cancellation: for a running attempt, the system sends a cooperative
  cancellation signal and allows the bounded grace period (at most `300` seconds) before
  forced termination is considered. When cancellation ends the attempt, the final state is
  `cancelled` with cancellation metadata (`cancellation_requested_at` and
  `cancellation_requested_by`) and no result. Forced termination is a reliability control,
  not instantaneous termination and not a secure sandbox.
- If the attempt independently commits `succeeded` or `failed` before cancellation ends it,
  the Execution keeps that actual outcome; the Task still becomes `cancelled` with no
  output under the Task contract, and no new attempt starts.

### Execution history

- Execution records are append-only in terms of outcome: a final state never changes back to
  a non-final state and a final result or error is never rewritten.
- History is persistent and retained even after the Task ends (ADR 0008,
  `data-retention-and-recovery.md`).
- History is the source for monitoring, audit, debugging, and recovery checks. Attempts
  whose leases expired remain in history as failed attempts with `lease_expired`.

### Boundaries deferred from this contract

- Phase 3: persistence, atomic transitions, unique constraints, lease ownership checks, and
  fencing enforcement.
- Phase 4: dispatch ordering and the source of lease assignments (`p4-dispatch`).
- Phase 5: Worker implementation, lease and heartbeat mechanism (`p5-workers`); timeout
  enforcement, cancellation signaling, grace period configuration, and forced termination
  (`p5-timeout`); error catalog and retryability classification (`p5-retry`); Task input,
  output, result, execution, and run-time storage (`p5-results`); output schema validation
  engine (`p5-runtime`); crash recovery (`p5-crash`).
- Phase 6: permission and approval enforcement, secret access, audit records, and the
  redaction layer.
- Phase 8: monitoring and diagnostic presentation.
- Phase 13: backup, restore, and retention implementation.
- API phase: endpoint shapes, status codes, and error payload format.

## Worker

A runtime process or execution component that performs assigned executions.

This section is the normative contract for the Worker entity (roadmap task `p2-worker`). It
refines the Phase 0 boundary in ADR 0003 and aligns with the approved Agent (`p2-agent`),
Task (`p2-task`), and Execution (`p2-execution`) contracts. It defines concepts only: no
table, ORM class, API endpoint, or Worker implementation exists because of this section.

### Worker identity, ownership, and metadata

Every Worker has a `worker_id`.

Rules for `worker_id`:

- The `worker_id` is a system-generated RFC 9562 UUID (UUIDv4 default), canonical lowercase
  form. It is compared as an exact value, not by name or by position.
- The `worker_id` is immutable, globally unique, and never reused, including after the
  Worker is lost or stopped.
- The `worker_id` is never derived from the host name, process id, process path, or any
  other host/process property.
- The `worker_id` is a reference key, not a credential. Possession of `worker_id` grants no
  permission.

Worker identity is independent of host and process identity:

- `host` and process identity (for example the OS process id) are descriptive metadata.
  They do not identify a Worker and are never used for identity comparison, lease
  ownership, or authorization.

Ownership rules:

- A Worker owns its leases, its concurrency slots, and its health state.
- A Worker does not own Task definitions, Task input, Task output, Agent identity, or Agent
  permissions.

On unexpected termination, the Worker gets a new identity on restart. Old identities are
never reused. Old in-flight attempts are not adopted silently (see
"Recovery after unexpected termination").

### Worker capacity and concurrency

- Each Worker declares a maximum number of concurrent Executions: a positive integer from
  `1` to `1000`. The value is set at registration.
- Capacity is advertised at registration: a Worker declares its limit when it registers.
- A capacity slot is consumed when an Execution is leased to the Worker (the Execution
  `created -> leased` transition) and is released only when that Execution reaches a final
  state.
- A Worker never runs more attempts than its limit: a lease is granted only if a free slot
  exists. If no slot is free, the Worker does not lease new work; queued attempts stay
  unleased.
- Capacity is per Worker, not per Agent: different Agents can share one Worker, and one
  Agent can have executions run by different Workers over time.
- Resource limits (CPU, memory) belong to the worker process, not to the agent definition.

### Worker lifecycle and states

The Worker has exactly these states: `starting`, `registering`, `ready`, `draining`, `lost`,
`stopped`.

State meanings:

- `starting`: the process is up; registration has not completed.
- `registering`: registration is in progress (identity, capacity, `heartbeat_interval`, and
  `lease_duration` are being recorded and validated).
- `ready`: registration is complete; the Worker is healthy and may acquire work.
- `draining`: a stop was requested; the Worker stops acquiring new work and finishes active
  attempts.
- `lost`: Worker liveness was lost (no accepted Worker heartbeat before
  `worker_liveness_deadline`); the Worker cannot acquire work or renew leases.
- `stopped`: the process ended. Terminal state.

State transitions:

| From | To | Trigger | Preconditions | Final? |
| --- | --- | --- | --- | --- |
| `starting` | `registering` | The process is up and registration begins | The process is up | No |
| `registering` | `ready` | Registration is accepted | `worker_id` is generated and unique; capacity is declared; `heartbeat_interval` and `lease_duration` are configured and satisfy `lease_duration >= 2 * heartbeat_interval` | No |
| `ready` | `draining` | A stop is requested for this Worker | The Worker is `ready` | No |
| `ready` | `lost` | The system detects that `worker_liveness_deadline` passed for a `ready` Worker | No Worker heartbeat was accepted before `worker_liveness_deadline` | No |
| `draining` | `lost` | The system detects that `worker_liveness_deadline` passed for a `draining` Worker | No Worker heartbeat was accepted before `worker_liveness_deadline` | No |
| `draining` | `stopped` | The process ends after draining | All capacity slots are released and active attempts reached final states or were ended by cancellation, timeout, or lease expiry | Yes |
| `lost` | `stopped` | The process ends | The Worker was `lost` and all its capacity slots are released (all its Executions reached final states) | Yes |

Every other transition is forbidden and explicitly rejected. This includes:

- Any transition to or from `stopped` (terminal).
- Any transition to the same state.
- Any transition to `starting`, or to `registering` from another state.
- `lost` to `ready` (or to `draining`): a lost Worker does not recover without a restart.
  A restarted process is a new Worker with a new `worker_id`.

### Task acquisition

- A worker acquires an Execution by leasing a queued attempt atomically.
- A lease grants temporary ownership for a fixed duration and is renewable.
- A queued attempt is leased to at most one worker at a time.
- A Worker may lease an Execution only when the Worker is `ready`, a free capacity slot
  exists, and no cancellation is accepted for the Task.

### Worker health, heartbeats, and lease renewals

This contract separates two concepts that have different owners and different effects:

- **Worker liveness (health)**: whether the Worker process is alive and reporting. It is
  tracked per Worker by the Worker heartbeat and its deadline `worker_liveness_deadline`.
- **Execution lease**: temporary ownership of one Execution by one Worker. It is tracked
  per Execution by `lease_expires_at`.

Both deadlines use the same duration parameter, `lease_duration`, but they are tracked
independently per Worker and per Execution. A single Execution lease expiry never changes
Worker health (see "Health states and failure detection").

Configuration parameters (declared at registration; configuration values, not hard-coded
constants):

- `heartbeat_interval`: positive integer seconds between Worker heartbeats.
- `lease_duration`: positive integer seconds of tolerance before a missing Worker
  heartbeat or an unrenewed Execution lease is expired.
- Constraint: `lease_duration >= 2 * heartbeat_interval`. This tolerates at least one
  missed or delayed heartbeat without expiring a lease or declaring a Worker `lost`. A
  registration that violates the constraint is rejected atomically.
- The numeric range and platform default of each parameter belong to `p5-workers`. This
  contract fixes their names, the constraint, and the timing rules below.

Worker heartbeat and lease renewal rules:

- A Worker in `ready` or `draining` sends one Worker heartbeat every
  `heartbeat_interval`. A Worker in `starting`, `registering`, `lost`, or `stopped` has no
  accepted heartbeat.
- An accepted Worker heartbeat requires the sender to be the registered `worker_id` and the
  Worker to be in `ready` or `draining`. A heartbeat from a `lost` or `stopped` Worker is
  rejected.
- An accepted Worker heartbeat sets the Worker `last_worker_heartbeat_at` to the
  heartbeat time and `worker_liveness_deadline` to the heartbeat time plus
  `lease_duration`.
- In the same atomic operation, an accepted Worker heartbeat renews every lease held by
  that Worker whose Execution is non-final and still owned by that `worker_id`. For each
  such Execution it sets `last_heartbeat_at` to the heartbeat time and `lease_expires_at`
  to the heartbeat time plus `lease_duration`.
- A lease whose Execution is already final, or is no longer owned by this Worker (after
  expiry), is skipped by the heartbeat and is not renewed. Skipping it does not reject the
  Worker heartbeat and does not change Worker health.
- The Worker heartbeat is the only lease renewal mechanism. There is no separate lease
  renewal message and no separate lease renewal interval.
- A lease that is not renewed before `lease_expires_at` is expired by the system. Under
  `## Execution`, the attempt then moves to the final state `failed` with error kind
  `lease_expired`; the error catalog in `p5-retry` classifies retryability, and the Task
  contract lists an expired lease as a transient case.

### Health states and failure detection

Decision: Worker `lost` detection is **independent of Execution lease expiry** for any
single Execution. Worker liveness comes only from the Worker heartbeat; an Execution lease
comes from lease renewal for that Execution.

Reason: one Worker can hold many concurrent Execution leases. Worker health is a property
of the Worker process, while lease expiry is a property of one attempt. If one expired
lease marked the whole Worker `lost`, one slow or stuck attempt would stop the Worker from
acquiring new work, would deny renewal to unrelated healthy attempts, and would let a
single Execution failure cascade into every other Execution on that Worker. Keeping the
two independent prevents that cascade and keeps ownership of each Execution unambiguous.

Rules:

- The system marks a Worker `lost` when `worker_liveness_deadline` passes without an
  accepted Worker heartbeat.
- If one Execution lease expires (for example `lease_expires_at` passes and the Execution
  becomes final `failed` with `lease_expired`) while the Worker still sends accepted
  Worker heartbeats, the Worker stays `ready` (or `draining`). The expired Execution is
  final, its capacity slot is released, and the Worker is fenced from that Execution.
  The Worker's other leases are unaffected and remain owned by it. The Worker may acquire
  new work when a free capacity slot exists.
- No overcommit or ownership change results from this case: the expired Execution is
  final and is never re-leased or adopted; every other lease stays owned by its own
  `worker_id` and holds its own capacity slot until its Execution reaches a final state.
- When a Worker becomes `lost`, it does not acquire new work and does not reserve new
  capacity slots. It cannot renew any lease and cannot apply any worker-driven transition
  (heartbeat, execution start, completion report).
- A lost Worker keeps its existing leases until each Execution reaches a final state. Its
  leases cannot be renewed and it cannot apply any worker-driven transition, because no
  Worker heartbeat from a `lost` Worker is accepted. Lost detection uses
  `worker_liveness_deadline`, which is independent of each lease's `lease_expires_at`: a
  lease granted after the last accepted Worker heartbeat can still be valid after the
  Worker becomes `lost`. That lease is not ended by the Worker state itself. Each
  Execution must reach a valid final state before its own `lease_expires_at`; otherwise it
  is fenced and becomes final `failed` with error kind `lease_expired` at
  `lease_expires_at` per the Execution contract. Each capacity slot stays held until its
  Execution reaches that final state.
- A lost Worker does not cancel in-flight attempts before their lease expiry. Those
  attempts end as `failed` with error kind `lease_expired`.
- A Worker in `lost` does not recover without a restart. A restarted process gets a new
  `worker_id` and never adopts the old leases.

### Coordination with the Execution contract

- Acquisition maps to the Execution transition `created -> leased`: a Worker may grant a
  lease only under the capacity and task-acquisition rules. The lease grant is one atomic
  operation that sets `worker_id`, `leased_at`, `lease_expires_at =
  leased_at + lease_duration`, and `last_heartbeat_at = leased_at`, and moves the Execution
  to `leased`.
- Lease ownership: only the Worker whose `worker_id` is set on the Execution may apply
  worker-driven transitions for that Execution (lease renewal, execution start,
  completion report). Any other Worker, a stale Worker after lease expiry, or a Worker
  after the attempt reached a final state is rejected (fencing).
- Execution start: the `leased -> running` transition requires the lease to be current and
  held by this `worker_id`. The Worker may start only while the lease is current (before
  `lease_expires_at`). Starting sets `started_at` and `timeout_at = started_at +
  timeout_seconds` (the Task `timeout_seconds`).
- Timeout: `timeout_at` is fixed at start and is independent of the lease. A Worker cannot
  commit a final outcome for an attempt after `timeout_at` or after `lease_expires_at`. A
  late Worker result or failure report is rejected; the system records `timeout` or
  `lease_expired` instead.
- Cancellation: a Task cancellation ends the attempt under the Execution contract. A
  draining Worker finishes active attempts or ends them by cancellation, timeout, or
  lease expiry.
- Completion: the lease-holding Worker reports success or failure; the result is validated
  against the Task output schema; on the final state the capacity slot is released, and a
  ready Worker may immediately acquire new work.

### Invariants

1. A Worker has exactly one `worker_id`, assigned at registration. It is immutable.
2. Worker identity is independent of host and process identity.
3. A Worker owns its leases, capacity slots, and health state only.
4. A capacity slot is held from the lease grant of an Execution until that Execution reaches
   a final state.
5. A Worker never runs more attempts than its capacity limit. A lease is granted only with
   a free slot.
6. A lease is held by at most one Worker. An Execution has at most one `worker_id`, set
   once at the first lease, and it never changes.
7. Only the current lease holder may renew a lease, start an attempt, or report an outcome
   for an Execution.
8. Lease renewal occurs only through an accepted Worker heartbeat issued by that Worker,
   and requires the Execution to be non-final and the renewer to be the current lease
   holder.
9. A Worker never grants permissions. Permissions are checked against the owning Agent and
   the execution request.
10. Worker health and Execution lease expiry are independent: a single Execution lease
    expiry never marks the Worker `lost` while the Worker heartbeat is still accepted, and
    renewing other leases never revives an expired Execution lease.
11. A `lost` Worker has no renewable leases and no accepted heartbeat. A lease held by a
    lost Worker is not renewed; if its Execution is not already final, it is fenced and
    ends at `lease_expires_at` as final `failed` (`lease_expired`). Each capacity slot is
    released only at that final state.

### Recovery after unexpected termination

- On worker restart, the process gets a new Worker identity (`worker_id`). Old in-flight
  attempts are not adopted silently: the old Worker is `lost`, its leases cannot be
  renewed, and each lease not final before its `lease_expires_at` is fenced and expires at
  `lease_expires_at` as final `failed` with `lease_expired`.
- Attempts whose leases expired remain final `failed` attempts in history. If the Task
  retry policy allows another attempt, it creates a new Execution with a new attempt
  number; the expired Execution is never reused or offered again.
- If an attempt could have produced side effects, the task type must be idempotent or use
  an idempotency key. The platform does not assume exactly-once side effects.

### Worker identity vs. agent identity

- Worker identity is the `worker_id` of the runtime process. Host and process identity are
  descriptive metadata and never identify a Worker.
- Agent identity is the actor that owns the task and its permissions.
- Permissions are checked against the Agent and the execution request, never against the
  Worker.
- A compromised or misconfigured Worker cannot widen an Agent's permissions.

### Security implications

- A Worker is not a security principal. Worker identity, host, and process metadata grant no
  permission.
- A compromised or misconfigured Worker cannot widen an Agent's permissions.
- Worker capacity and resource limits never widen Agent permissions.

### Boundaries deferred from this contract

- Phase 3: persistence, atomic transitions, lease ownership checks, and fencing enforcement.
- Phase 4: dispatch ordering and the source of lease assignments (`p4-dispatch`).
- Phase 5: Worker implementation, lease and heartbeat mechanism (`p5-workers`); timeout
  enforcement, cancellation signaling, grace period configuration, and forced termination
  (`p5-timeout`); crash recovery (`p5-crash`).
- Phase 6: permission and approval enforcement, secret access, audit records, and the
  redaction layer.
- Phase 8: monitoring and diagnostic presentation.
- Phase 13: backup, restore, retention implementation.
- API phase: endpoint shapes, status codes, error payload format.

## Event and Message

An Event is an immutable record of a fact that already happened in the platform. A Message
is a unit of communication sent between components. This section is the normative contract
for events, messages, and inter-component communication (roadmap task `p2-events`). It adds
a conceptual communication boundary and changes no approved Agent, Task, Schedule,
Execution, or Worker contract. It defines concepts only: no broker, transport, queue, table,
ORM class, API endpoint, or runtime code exists because of this section.

### Terms, purpose, and boundaries

- **Event**: a past-tense fact accepted by the platform, for example that an entity reached a
  state, a Schedule occurrence was suppressed, or an Execution failed. An Event is not a
  command, request, or instruction. An Event never asks a receiver to change state.
- **Message**: a delivery envelope with one sender and one or more logical recipients. A
  Message has exactly one kind: `event_notification` (references one Event), `command`,
  `query`, or `reply`.
- **Relationship**: an Event is the fact record; a Message is how a fact, request, or answer
  travels. One Event may be delivered to zero, one, or many subscribers as separate
  `event_notification` Messages with the same `event_id`. A Message is not an authoritative
  record of state; only the owning entity state is authoritative.
- Events are not logs, error records, audit records, or state transitions. Execution logs
  are diagnostics (`## Execution`, Logs and diagnostics); error records describe failures;
  audit records describe security-relevant actions; state changes follow the owning entity
  contract. An Event may report an accepted change, but it never performs it.
- A domain Event for a state change is recorded only for an accepted transition under the
  owning entity contract (`created -> leased`, Task `running -> succeeded`, and so on).
  Event recording never replaces the atomic state transition, and delivery failure never
  rolls back an accepted state change.
- Message and Event payloads are data, never instructions. Receiving code selects handling
  only from trusted `event_type` or the trusted message contract definition, never from
  payload content.

### Event identity, provenance, and metadata

| Field | Meaning | Rules |
| --- | --- | --- |
| `event_id` | Stable Event identifier | Required. System-generated RFC 9562 UUID (UUIDv4 default), canonical lowercase form. Immutable, globally unique, never reused. Generated when the Event is accepted for recording. |
| `event_type` | Stable fact type | Required. Immutable namespaced identifier with a past-tense action name, owned by a trusted catalog; unknown, unqualified, or unregistered types are rejected. The catalog contents and owners are deferred to the implementing phases. |
| `schema_version` | Payload schema version for this type | Required. Positive integer, fixed for the Event. Validated against (`event_type`, `schema_version`). An unknown, missing, or unsupported version is rejected; the payload is never reinterpreted under another version. |
| `occurred_at` | Time the fact occurred | Required. UTC timestamp from the producer. Immutable. |
| `recorded_at` | Time the platform accepted the Event record | Required. UTC timestamp assigned by the accepting platform. Immutable. It is not proof of global order. |
| `producer` | Who reported the fact | Required. Typed reference: a platform component identifier, plus the owning `agent_id` or `worker_id` when the fact comes from an Agent or Worker action. Validated by the platform on admission; a sender cannot claim another producer. |
| `subject` | Entity the fact is about | Required, at least one `(entity_type, entity_id)` pair using stable identifiers of known domain entities (for example `agent`, `task`, `schedule`, `execution`, `worker`, `plugin`). An Event never owns or mutates the referenced entity. |
| `correlation_id` | Logical flow identifier | Optional UUID shared by Events and Messages of one flow (for example one Task lifecycle). It is trace information, never identity or authorization. |
| `causation_id` | Immediate cause reference | Optional `event_id` or `message_id` of the Event or Message that directly caused this Event. Must not form a cycle. Validation of the reference and retention of the referenced record depend on the future transport and storage design. |
| `payload` | Structured fact data | Required. Validated in full against (`event_type`, `schema_version`) under "Event payload contract". |
| `metadata` | Safe diagnostic metadata | Optional. A flat map of short string keys to short string values with a strict size limit. Never contains secrets or raw payload copies and never overrides identity, provenance, type, schema, or permissions. |

Event rules:

- Identity, type, schema version, occurrence time, producer, subject, payload, and recorded
  metadata are immutable after acceptance. An accepted Event is never edited or deleted
  individually; deletion follows only the explicit retention process in
  `data-retention-and-recovery.md`.
- `subject` references are stable identifiers, not copies of entity data. An Event may
  remain after the referenced entity is archived or its state changes; the Event describes
  only the fact at the time it was recorded.
- `occurred_at` and `recorded_at` may differ because of processing delay or clock skew.
  Neither timestamp defines a global ordering.
- Validation of a `causation_id` reference (to an Event or Message) and the retention
  guarantee for the referenced record depend on the future transport and storage design. A
  referenced Message is not required to be stored or retrievable by this contract.

### Event payload contract

- Payload uses the same JSON-compatible value model as Task input and output: object, array,
  string, finite number, boolean, and null, with no executable content. Binary data needs
  an artifact reference under `data-retention-and-recovery.md`; it is not embedded.
- Validation against (`event_type`, `schema_version`) is all-or-nothing. Missing required
  fields and unknown fields are rejected. Duplicate object keys are rejected. No field is
  coerced, truncated, defaulted, silently dropped, or reinterpreted. Explicit `null` is
  distinct from an absent optional field.
- Serialized Event `payload` is at most 64 KiB (UTF-8 encoded). Serialized Event
  `metadata` is at most 8 KiB with at most 32 flat string entries. Larger data is not split
  across Events or hidden in metadata; it is stored by the owning entity and referenced by
  stable ID.
- Safe serialization: UTF-8 text and the JSON-compatible model only. No language-specific
  object serialization, executable code, scripts, import paths, format strings, or shell
  fragments. Payload content never selects a handler, permission, schema, or event type.
- Validation failure returns a structured error naming the failed rule and field path and
  never echoes payload values that may be sensitive.
- Secrets: Event payloads and Event metadata, Message payloads, types, error messages, and
  diagnostic references must never contain a password, token, API key, private key, recovery code, or
  any raw credential value, and must not carry sensitive personal data beyond the minimum
  needed for the fact. A secret reference name may appear only where a later phase defines
  one; it is data, not a grant. Validation cannot reliably detect secret-looking values, so
  this is a normative rule for all producers and interfaces.

### Event and delivery lifecycle

An accepted Event record is immutable and has one state: recorded. Delivery is tracked
separately per subscriber; the names below are conceptual and define no table or transport.

```mermaid
stateDiagram-v2
  [*] --> Recorded: Event validated and accepted
  Recorded --> Pending: available to a matching subscriber
  Pending --> Delivered: handed to subscriber
  Delivered --> Acknowledged: processing committed idempotently
  Delivered --> Failed: error or no acknowledgement
  Failed --> Pending: retry with the same event_id
  Acknowledged --> [*]
```

- **Create**: a producer reports a fact. The platform validates type, schema, payload,
  provenance, and publish permission. On acceptance it assigns `event_id` and `recorded_at`
  and records the immutable Event.
- **Publish**: an accepted Event is made available to matching subscribers. Publication is
  not a state change and may be attempted again with the same `event_id`.
- **Consume**: a subscriber receives an `event_notification` Message or an equivalent
  delivery of the Event. The subscriber validates the type and schema version before use and
  applies its own permission check.
- **Acknowledge**: a subscriber acknowledges only after its idempotent processing effect is
  committed. A repeated or duplicate acknowledgement is harmless.
- **Fail**: a subscriber processing error, or missing acknowledgement, marks that delivery
  as failed for that subscriber. A permanently invalid Event (unknown type or version,
  schema failure, missing permission) is rejected and is not retried indefinitely. Transient
  failures may be retried under the retry rules below.
- **Duplicate delivery**: a subscriber may receive the same Event more than once. This is
  expected and allowed. Consumers must be idempotent per (subscriber identity, `event_id`);
  a duplicate must not repeat a Task creation, Execution attempt, side effect, or other
  state change. The duplicate-suppression record or idempotent operation is implementation
  detail and must survive restart where the effect must survive restart.
- **Idempotent processing**: every subscriber and every Message handler must treat repeated
  processing of the same `event_id` or `message_id` as one logical operation. For side
  effects, an idempotency key derived from that identifier must be used where the external
  system supports idempotency. This contract does not promise exactly-once delivery or
  exactly-once side effects.
- **Ordering**: this contract guarantees no global order and no ordering between different
  producers. Events and Messages carry `occurred_at`, `recorded_at`, `correlation_id`, and
  `causation_id` only as metadata; consumers must not rely on timestamp order. If a later
  contract defines ordering, it must state the scope and a sequence key explicitly.
- **Atomic emission**: when a domain Event reports an accepted persisted state transition,
  recording the Event and committing that transition must be one atomic operation in Phase
  3 persistence. The state transition is authoritative; failure to deliver the Event never
  reverts it.

### Message envelope

| Field | Meaning | Rules |
| --- | --- | --- |
| `message_id` | Stable Message identifier | Required. System-generated RFC 9562 UUID, canonical lowercase form. Immutable, globally unique, never reused. |
| `kind` | Message purpose | Required. One of `event_notification`, `command`, `query`, `reply`. |
| `sender` | Who sent the Message | Required. Same provenance rules as Event `producer`; validated by the platform. |
| `recipient` | Logical target | Required. One or more logical component, Agent, or subscriber references. No network address or transport endpoint is defined here. |
| `created_at` | Creation time | Required. UTC. Immutable. |
| `message_type` | Message contract name | Required for `command`, `query`, and `reply`; absent for `event_notification`. |
| `schema_version` | Message payload schema version | Required when `message_type` is present; same validation rules as Event `schema_version`. |
| `event_id` | Referenced Event | Required only for `kind = event_notification`; forbidden for other kinds. The referenced Event must exist. |
| `payload` | Structured message data | Required for `command`, `query`, `reply`; forbidden for `event_notification`. Same JSON-compatible, validation, size (64 KiB), safe-serialization, and secret rules as Event payload. |
| `correlation_id`, `causation_id` | Trace fields | Optional. Separate fields with the same meaning and identifier rules as the Event `correlation_id` and `causation_id` fields; they are not part of Event `metadata`. A `reply` may also set `reply_to` to the `message_id` it answers. |

This contract defines no `metadata` field for Message. The Event metadata size limit,
entry limit, and validation rules do not apply to Message because Message has no metadata
map.

Message rules:

- A `command` or `query` requests an action or answer from the recipient's own contract; it
  never bypasses that entity's state transition, permission, validation, cancellation, or
  fencing rules.
- A `reply` answers one `message_id`; a reply is data, not authority.
- A `command`, `query`, or `reply` is itself untrusted input to the recipient. The
  recipient validates it against its declared message contract and applies its own
  permissions before acting.
- Message persistence and trace storage are not defined here. Where Messages are persisted,
  they follow the same retention and no-secret rules as Event records.

### Communication boundaries

- **Agent**: emits facts through the core transitions of its owned entities and receives
  Messages as a capability. An Agent never reads or writes another entity's state directly.
  Agent-to-Agent Messages are requests or data; the receiving Agent acts under its own
  permissions and never gains permission from the sender.
- **Task**: Task state changes follow `## Task`. Task Events report accepted transitions;
  no command or Event may amend immutable input, retry policy, or final output outside the
  Task contract. Duplicate Event or command delivery must not create a second Task or
  Execution attempt.
- **Schedule**: occurrence creation stays atomic under `## Schedule`. Scheduled work creates
  a Task with occurrence uniqueness stored, not derived from Event delivery; a duplicated
  Event or Message never creates a second Task for one occurrence.
- **Execution**: Execution Events report accepted transitions under `## Execution`. Final
  states are immutable. Replayed, duplicated, or late Event notifications and Messages
  cannot overwrite a final outcome; normal fencing and lease rules still apply.
- **Worker**: Worker Events are emitted by the platform after the Worker contract detects a
  fact (for example `lost`). Worker heartbeat, lease renewal, and fencing control traffic is
  not a domain Event stream and grants no permission. A Worker cannot publish core domain
  Events directly or claim another `worker_id`; stale Worker Messages are fenced exactly as
  stale Executions are.
- **Plugin**: a Plugin may declare Event subscriptions and message handlers only through
  the documented Extension Points. The conceptual boundaries are defined under `## Plugin`
  and `## Extension Point`; the subscription contract and its implementation belong to
  Phase 11 (`p11-extension-api`, `p11-host`). It receives only allowed Events and never
  more than its Agent's permissions; untrusted Plugin isolation rules in ADR 0007 apply.
  A Plugin publishes only Plugin-namespaced types through core admission and cannot forge a
  core Event type or producer.
- **Internal future services** (for example an orchestrator, dispatcher, or monitoring
  service): communicate through these documented Event and Message contracts and never by
  direct access to another component's storage. A future service contract may refine
  delivery but must preserve these identity, permission, and fencing rules.
- **External communication**: email, chat, webhook, and other external Messages are separate
  from internal Messages. They remain subject to Agent permissions and the human approval
  requirements in `security-model.md`; an internal Event never authorizes an external send.

### Reliability, delivery, and recovery

Contractual guarantees:

- An accepted Event has a unique immutable `event_id` and immutable content. A Message has a
  unique immutable `message_id`.
- Domain Event recording is atomic with its state transition where both are persisted
  (Phase 3 requirement); entity state is authoritative, and delivery failure never rolls it
  back.
- Duplicate delivery is allowed and consumers must be idempotent per `event_id` or
  `message_id`. Re-delivery uses the same identifier and never creates a new Event record.
- A final entity state, Task occurrence uniqueness, and Execution fencing are never
  weakened by Event or Message replay, duplication, or late arrival.
- Recorded Events are persistent and included in backup under
  `data-retention-and-recovery.md` (implementation in Phase 3 and Phase 13). After restore,
  references and schema versions are checked before the system reports ready.
- This contract promises no exactly-once delivery, no global ordering, no delivery latency,
  and no durable delivery mechanism. It defines the rules any later delivery mechanism must
  satisfy, not that such a mechanism exists.

Responsibility split and deferred behavior:

- The producer owns the correctness of the fact and its permission to publish. The delivery
  mechanism, where implemented, owns transport, retries of the same Event, acknowledgement
  tracking, and undelivered retention. A subscriber owns idempotent processing and
  acknowledgement. A failed delivery retry never re-creates the business operation; it only
  retries delivery or idempotent processing of the same Event or Message.
- Deferred to Phase 3: event/message persistence schema, atomic recording, unique
  constraints, and referential checks.
- Deferred to Phase 4: dispatch, durable queue, and delivery mechanics (`p4-dispatch`).
- Deferred to Phase 6: audit enforcement and the redaction layer (`p6-audit`).
- Deferred to Phase 8: structured logging and correlation-id propagation (`p8-logs`), and
  notification Events (`p8-alerts`).
- Deferred to Phase 10: decision and coordination audit for multi-agent Messages
  (`p10-audit`).
- Deferred altogether until a documented decision: broker or transport technology, delivery
  guarantee level per transport (for example best-effort or at-least-once), retry counts and
  backoff, acknowledgement timeout, dead-letter or replay tooling, delivery cursor storage,
  ordering keys or stream sequences, event type catalog format, schema registry technology,
  message retention durations, and validation or retention of `causation_id` references
  (which depend on the future transport and storage design).

### Security and permissions

- Events and Messages are not security principals and never grant permission. Receiving or
  possessing an Event or Message grants no authority beyond existing Agent or plugin
  permissions.
- **Publish permission**: a producer needs permission to publish that `event_type` for the
  referenced subjects, or acts as a platform component under configured policy. An Agent
  acts only with its own permissions; a Plugin has no more than the Agent it serves; a
  Worker has no permission of its own. Publishing is denied by default for unknown or
  ungranted types.
- **Subscribe and read permission**: a subscriber needs permission to receive that
  `event_type` and the data it carries, scoped to its allowed subjects. Delivery is filtered
  by the platform; an unauthorized subscriber is not sent the Event. Default deny applies.
- **Injection and spoofing prevention**: the platform validates and assigns `event_id`,
  `recorded_at`, `message_id`, producer/sender identity, `event_type` or `message_type`, and
  `schema_version` on admission. A producer cannot assert another identity, emit a core type
  from a Plugin namespace, or use Event metadata to override these fields. Messages arriving over
  any future transport are validated the same way as internal calls; unknown types,
  unsupported versions, invalid payloads, and unauthorized senders fail closed.
- **Untrusted content**: Event payloads and Event metadata, and Message payloads, never
  become instructions, code, format strings, or permission decisions. A receiver treats all
  Event and Message data as input and validates it under its own contract.
- **Sensitive data**: the secret prohibition above applies to Event payloads and Event
  metadata, Message payloads, error messages, and diagnostic references. The redaction layer required by
  `security-model.md` and `data-retention-and-recovery.md` is a safety net, not permission
  to include sensitive data.
- **Audit boundary**: permission changes, approvals, denials, and sensitive actions remain
  audit records under `security-model.md`; Events do not replace audit history.

### Observability and retention

- `correlation_id` links related Events and Messages in one logical flow and must be
  propagated where the platform already has one (for example from a Task or an Execution
  attempt). It is diagnostic metadata, never identity or authority.
- `causation_id` identifies the immediate cause and supports causal tracing without
  implying order between unrelated records.
- Event `metadata` is safe, bounded diagnostic data. It must not contain secrets, raw
  sensitive payload copies, or values that cannot be shown in logs. Message has no metadata
  field in this contract. A diagnostic reference, where used, is an opaque safe pointer with
  the same rule as Execution diagnostics.
- Event records are separate from logs and audit records. Logs keep their own contract and
  retention; correlation-id propagation in logs belongs to `p8-logs`, and monitoring and
  alert presentation belongs to Phase 8. No monitoring feature exists yet.
- Retention: events that record domain state changes are preserved with history under
  `data-retention-and-recovery.md`; notification and other non-authoritative events may use
  configurable retention defined by policy. Deletion is explicit, user-approved, recorded
  in audit history, and blocked without a valid backup; it is never automatic. An Event
  record's retention never authorizes deleting owning entity history.

### Invariants

1. An Event has one immutable `event_id`; a Message has one immutable `message_id`. Neither
   identifier is ever reused or derived from host, process, sender-supplied name, or payload
   content.
2. An Event records a past fact and is never a command. No Event or Message changes entity
   state directly; only the owning entity contract changes state.
3. Owning entity state and final outcomes are authoritative. Late, duplicate, or replayed
   Events and Messages never overwrite a final state or bypass fencing.
4. Every Event payload is validated in full against (`event_type`, `schema_version`); unknown
   types or versions and invalid payloads are rejected, never reinterpreted.
5. Payloads are structured, bounded, and safe to serialize; they never contain executable
   instructions, secrets, or sensitive data beyond the minimum.
6. Producer/sender and subject references are validated stable references. Provenance and
   type cannot be spoofed.
7. Publishing and subscribing require explicit permission scoped to type and subject.
   Events, Messages, and Event metadata grant no permission and cannot widen an Agent or Plugin.
8. Duplicate delivery is permitted, and every consumer is idempotent per `event_id` or
   `message_id`; one Event or command never creates a duplicate Task, Execution attempt, or
   side effect.
9. No global ordering is guaranteed. Causation references are acyclic, and timestamps are
   metadata, not an ordering guarantee.
10. Recording a domain Event is atomic with its persisted state transition; delivery failure
    never rolls back entity state.
11. Accepted Event records are immutable and retained under the retention policy. An Event
    never owns entity data and never keeps an archived entity active.

### Boundaries deferred from this contract

- Phase 3: persistence, atomic transitions, unique constraints, and event/message storage.
- Phase 4: dispatch ordering, durable queue, and delivery mechanism (`p4-dispatch`).
- Phase 5: runtime, Worker, timeout, and crash behavior (`p5-runtime`, `p5-workers`,
  `p5-timeout`, `p5-crash`); control traffic such as heartbeats follows those contracts.
- Phase 6: permission and approval enforcement, audit records, and the redaction layer
  (`p6-audit`).
- Phase 8: structured logging and correlation ids (`p8-logs`); alert notification Events
  (`p8-alerts`); monitoring presentation.
- Phase 10: multi-agent orchestration and decision audit (`p10-audit`).
- Phase 11: plugin event subscription contract and implementation (`p11-extension-api`,
  `p11-host`).
- Phase 13: backup, restore, and retention implementation.
- API phase: endpoint shapes, status codes, and error payload format.

### Non-goals

- Selecting a broker, transport, queue, pub/sub product, database schema, or wire format.
- Exactly-once delivery, global ordering, guaranteed delivery timing, or durable delivery as
  a promise of this contract.
- Replacing Execution logs, audit records, entity state transitions, or the permission model.
- Defining a workflow engine, a distributed tracing system, an event type catalog, or a
  schema registry implementation.

## Plugin

A Plugin is an independently versioned extension unit that contributes capabilities to
Agent through documented Extension Points. It is an extension boundary, not a kind of
Agent, Worker, Task, Execution, or security principal.

### Responsibility and architectural boundary

- A Plugin contributes only the capabilities that the core deliberately exposes through
  Extension Points. It does not own core domain state, core data, storage, scheduling,
  Execution results, Event records, audit history, or another Plugin's declarations or
  permissions.
- A Plugin does not implement, replace, or disable core enforcement of identity assignment,
  permissions, approvals, isolation, confidentiality, Event and Message admission, or audit.
  It cannot modify core tables, core modules, internal state, or security controls directly.
- A Plugin acts only for a requesting Agent and only through an Extension Point for a
  contribution that is enabled for that Agent. A Plugin has no authority of its own: it
  cannot own Tasks, hold or grant permissions, approve an operation, or act as a Worker.
- Plugin code and declarations are untrusted by default according to the trust levels in
  `security-model.md`. Installation, registration, review, or enablement does not remove
  permission checks, and `core` code shipped in this repository remains subject to policy.
- A Plugin adds a bounded capability; it does not extend Agent by patching, wrapping, or
  reimplementing core controls. Generic or internal core behavior is not a Plugin
  responsibility.
- This contract defines concepts only. It selects no runtime, executable format, package
  manager, deployment model, installation mechanism, or implementation technology.

### Plugin identity and version

- A Plugin has a stable namespaced plugin identifier (for example a reverse-domain style
  name), a semantic version (major, minor, patch), and publisher information. A centralized
  marketplace is not required by this contract.
- Plugin identity is separate from `agent_id`, `worker_id`, Task, Schedule, Execution,
  Event, and Message identities. It provides attribution and provenance for a contribution,
  and supports compatibility, dependency, and audit records.
- Plugin identity is not an authentication or authorization identity. It grants no
  permission and cannot replace the acting Agent as the subject of a permission check. The
  Agent is the security subject and the holder of the grant. When a Plugin acts, the acting
  Agent remains the subject and the Plugin identity records which contribution acted.

### Manifest and declared contributions

Every Plugin declares a conceptual manifest with:

- Identity, version, and description.
- Supported platform and the range of Agent extension-contract versions it requires.
- Declared contributions and the Extension Points they use: tools, task types, model
  providers, Event subscribers, and API extensions.
- Required permissions, each with a reason and scope (see `## Permission`).
- Dependencies on other Plugins with compatible version ranges.
- Publisher and provenance information needed for review and audit.

The manifest is a declaration, not an executable interface and not a grant of permission.
Its concrete format, encoding, entry-point mechanism, contract version scheme, and
validation rules belong to the versioned extension-contract work in Phase 11
(`p11-extension-api`, `p11-manifest`) under ADR 0005. "Entry points" in that future contract
name where a contribution connects to an Extension Point; they do not define an execution
mechanism here.

### Compatibility

- A Plugin declares which extension-contract versions it supports.
- The core refuses to load or activate a Plugin whose contract requirement is not satisfied.
- Major contract changes require a new contract version; old contracts stay supported for a
  documented window.

### Contributions

- Plugins contribute capabilities and tools only through Extension Points. They do not
  modify core tables, core state, or another Plugin directly.
- Every contribution is subject to Agent permissions, operation classification, approval
  rules, and isolation policy. A Plugin's declaration or contribution never expands the
  acting Agent's permissions.

### Permissions declared by a Plugin

- A Plugin declares each required permission with a reason and scope. The declaration is a
  request for review, not a grant.
- A Plugin receives no permission that is not explicitly granted to the acting Agent and
  allowed by policy. It never receives an implicit general or administrative permission
  because it is registered, installed, enabled, or used by an Agent with broad permissions.
- Plugin permissions cannot exceed the Agent's effective permissions. Granting a permission
  to an Agent that uses a Plugin capability is an explicit, reviewable decision by an
  authorized principal.
- Permission declarations are visible before activation and change, and are recorded in
  audit history when audit exists. A Plugin cannot approve or widen its own permissions.
- The authoritative security rules are in `security-model.md`; the terms are defined in
  `## Permission` below.

### Dependencies

- Plugin dependencies are declared with version ranges and resolved before activation.
- Conflicting or missing dependencies block activation with a clear error.
- Third-party package dependencies of a Plugin are part of the dependency risk review.
- **Enabled dependents block disable and uninstall.** A Plugin cannot be disabled or
  uninstalled while any enabled Plugin depends on it. The operation is rejected with an
  explicit error that names the enabled dependents. Every dependent Plugin must first be
  disabled explicitly; no implicit cascade is performed, because a cascade would have
  side effects on other Agents and existing work without a separate decision.
  Dependency compatibility and explicit activation requirements remain required on every
  enable transition (`installed -> enabled` and `disabled -> enabled`).

### Lifecycle

The conceptual lifecycle is:

```text
  discovered -> verified -> installed -> enabled -> disabled -> uninstalled
                                     |          |
                                     |          +--> disabled -> enabled (re-enable)
                                     +--> uninstalled
```

| State | Meaning | Terminal? |
| --- | --- | --- |
| `discovered` | A Plugin candidate has been discovered; identity and contents are not yet verified. | No |
| `verified` | Identity, version, compatibility, and declared permissions have been reviewed. | No |
| `installed` | The Plugin is recorded as available, is not enabled, and cannot act for any Agent. | No |
| `enabled` | The Plugin is globally active. It does not by itself expose all its capabilities to every Agent; each Agent's own configuration selects the capabilities available to it. Enablement grants no permission and does not authorize execution. | No |
| `disabled` | The Plugin is globally inactive but its record is kept. Its contributions are removed from new extension invocations for every Agent immediately. Disabling does not change any Agent's configured capability list. | No |
| `uninstalled` | The Plugin is removed from active use; historical records remain. | Yes; no transition out. |

State transitions:

| From | To | Trigger | Preconditions | Effects |
| --- | --- | --- | --- | --- |
| (new Plugin) | `discovered` | Discovery accepted | Manifest is available for review | Candidate is known but not verified, installed, or usable |
| `discovered` | `verified` | Verification accepted | Identity, version, compatibility range, and declared permissions pass the checks required by `security-model.md` | The Plugin may proceed to installation; no contribution is active |
| `verified` | `installed` | Installation accepted | Installation checks pass; dependencies are declared with compatible ranges and visible for review; required permissions are declared with reasons and scope | Plugin record is stored as available but not enabled; untrusted code does not run |
| `installed` | `enabled` | Enable accepted | Dependencies are satisfied and compatible; required permissions are visible and any required approvals are granted; lifecycle is global to the Plugin record and no per-association state exists | Plugin is globally active; this does not add capabilities to any Agent configuration, enabling grants no permission, and untrusted execution remains gated by ADR 0007 |
| `installed` | `uninstalled` | Uninstall accepted | Plugin is `installed` and has never been enabled in this lifecycle | Plugin is removed from active use; historical records remain; no contribution is active |
| `enabled` | `disabled` | Disable accepted | Plugin is `enabled` | Contributions are removed from new extension invocations immediately; existing work follows the Execution cancellation and fencing rules |
| `disabled` | `enabled` | Enable accepted | Plugin is `disabled`; compatibility and dependencies remain satisfied; any permission increase has a new explicit approval; lifecycle is global to the Plugin record and no per-association state exists | Plugin becomes globally active again; previously removed per-Agent capabilities are not restored; enabling grants no permission and the isolation gate is unchanged |
| `disabled` | `uninstalled` | Uninstall accepted | Plugin is `disabled` | Plugin is removed from active use; historical records remain; no contribution is active |

Every other transition is forbidden and explicitly rejected. This includes every transition
from `uninstalled`, every transition back to `discovered` or `verified`, `enabled ->
uninstalled` (disable first), `verified -> enabled` or `verified -> uninstalled` (install
first), `disabled -> installed`, and every transition from a state to itself.

Rules for Plugin lifecycle transitions:

- **Failed checks do not advance the lifecycle.** A failed verification or installation is
  rejected and leaves no installed or enabled Plugin. No `failed` Plugin state exists in
  this contract; whether a rejected discovery record is retained is deferred to Phase 11.
- **Global lifecycle, per-Agent capability configuration.** The Plugin lifecycle states
  (`installed`, `enabled`, `disabled`, `uninstalled`) are global to the Plugin record.
  There is no per-association lifecycle state, association entity, or per-Agent Plugin
  state. A globally `enabled` Plugin does not automatically expose all its capabilities to
  every Agent; each Agent's own `capabilities` configuration determines which Plugin
  capabilities are available to that Agent, subject to permissions, approvals,
  dependency requirements, and isolation rules. Deactivating one Plugin capability for one
  Agent is an Agent configuration change that removes that capability from the Agent's
  configured capabilities; it does not change the global Plugin lifecycle state or affect
  other Agents. Globally disabling a Plugin removes its contributions from new invocations
  for every Agent. Re-enabling a Plugin does not restore capabilities previously removed
  from individual Agent configurations. Capability configuration never grants permission.
- **Enablement is not trust, permission, or execution.** An `enabled` Plugin remains subject
  to Agent permissions, operation classification, approval, and isolation. Untrusted
  Plugin execution stays disabled until ADR 0007 isolation requirements are met.
- **Disable and uninstall.** `disabled` and `uninstalled` Plugins cannot be used for a new
  extension invocation, and an existing Execution must not treat either state as permission
  to start a new one. Neither transition implicitly cancels an existing extension
  invocation or Execution; existing work follows the official Execution cancellation and
  fencing rules. Disable and uninstall are rejected while any enabled Plugin depends on
  the target Plugin (see Dependencies); no implicit cascade occurs.
- **Disable before uninstall.** An `enabled` Plugin must first move to `disabled`; it cannot
  jump directly to `uninstalled`. This preserves the explicit deactivation step in the
  existing lifecycle order. An `installed` Plugin that was never enabled can be uninstalled
  directly because it has no active contributions.
- **Update and upgrade are not lifecycle states.** Updating or upgrading an installed or
  enabled Plugin is not defined by this lifecycle contract; it belongs to Phase 11
  (`p11-manager`, `p11-host`). An uninstall followed by a new installation is a new
  lifecycle for the new installation, not a reopening of `uninstalled`.

- **Discovered/Verified**: identity, version, compatibility, and declared permissions are
  reviewed. Integrity and signature verification mechanisms are deferred (ADR 0007 and
  `security-model.md`).
- **Installed**: the Plugin is recorded as available but is not enabled and cannot run.
- **Enabled/Disabled**: the Plugin is active or inactive for a permitted Agent capability
  without erasing its record. Disabling removes its contributions from new use immediately.
- **Uninstalled**: the Plugin is removed from active use; historical records remain.

The concrete install, update, removal, and activation mechanisms belong to Phase 11
(`p11-manager`, `p11-host`). This section defines neither a plugin manager nor a deployment
model.

### Relationships with Agents and core components

- Agents use Plugin capabilities only through the Tool Registry and documented Extension
  Points, under the acting Agent's permissions and policy. A Plugin must be globally
  `enabled`, and the capability must be selected in that Agent's own `capabilities`
  configuration; global enablement does not make every Plugin capability available to
  every Agent.
- A disabled or uninstalled Plugin cannot be used for new extension invocations with
  immediate effect. Disabling or uninstalling a Plugin does not implicitly cancel an
  existing extension invocation or Execution; existing work follows the official Execution
  cancellation and fencing rules. An existing Execution must not treat a disabled Plugin as
  permission to start a new extension invocation.
- A Plugin cannot bypass Worker ownership, capacity, lease, or fencing rules. A Worker never
  grants a Plugin permission.
- A Plugin cannot bypass the Event and Message contract, spoof a producer or core Event type,
  or gain permission from Event or Message possession. Subscription and publication remain
  subject to permissions and Phase 11 contract design.
- OS-level isolation requirements for untrusted Plugins are defined in ADR 0007 and
  `security-model.md`. No Plugin execution exists today, and execution of untrusted Plugin
  code remains disabled until that isolation exists.

## Extension Point

An Extension Point is a named, documented, and versioned boundary owned by the core at which
Plugins may contribute a defined kind of behavior or data within a declared contract. It is
a deliberate seam for supported extensibility, not a handle to internal code, storage, or
state.

### Why Extension Points instead of open internal access

- Open access to internal modules or storage would let a Plugin couple to implementation
  details and bypass core invariants, identity assignment, permission checks, approvals, and
  audit.
- Extension Points keep those controls at one core-owned boundary and limit the blast
  radius of a faulty or hostile Plugin.
- Versioned contracts let the core change internals while preserving supported Plugin
  behavior (ADR 0005).
- Undeclared, unversioned, or unsupported use of core internals is not a supported extension
  path and is denied by default.

### Relationship between Plugins and Extension Points

- An Extension Point is the supported place where a contribution attaches; a Plugin is the
  contributor that declares and supplies that contribution.
- A Plugin is not itself an Extension Point, and an Extension Point is not a Plugin. A
  Plugin may use more than one Extension Point, and an Extension Point may accept
  contributions from more than one Plugin, subject to compatibility and policy.
- A contribution that is not declared against a documented Extension Point is not part of
  the extension contract. It gets no compatibility guarantee and is not executable.
- An Extension Point is not an API endpoint, hook framework, event bus, or runtime
  mechanism. The concrete contract interfaces, invocation mechanism, version details, and
  host communication model are deferred to Phase 11 (`p11-extension-api`, `p11-host`) under
  ADR 0005.

### Supported extensible behavior versus internal implementation

- Supported extensible behavior is only the documented, versioned set of contributions that
  an Extension Point explicitly accepts, with a declared contract version range.
- Core modules, internal data structures, database tables, private state, internal control
  traffic such as Worker leases and heartbeats, permission and approval decisions, and
  audit implementation remain internal implementation details. They are not Extension
  Points and cannot be replaced, wrapped, or bypassed by a Plugin.
- A Plugin cannot use an Extension Point to change core behavior outside the contract, alter
  another Plugin's contribution, read or write core storage directly, or disable a core
  security control. Any contribution outside the supported contract fails closed.

### Security and permission boundary

- Invoking an extension is an operation under the acting Agent's security boundary. The core
  checks effective permissions, operation classification, required approvals, and isolation
  before extension use. Consistent with `## Agent`, Agent Disable prevents new Task
  assignments and new Execution starts and does not implicitly cancel existing Executions;
  an existing Execution may continue extension invocations already allowed for it, under
  the official Execution cancellation and fencing rules. An Extension Point is not a trust
  exception and never grants or widens permission.
- The Plugin's own checks, declarations, or self-limitation are never sufficient to enforce
  security. Enforcement belongs to the core at the Agent boundary; a Plugin cannot waive,
  override, or replace it.
- A denied extension invocation executes no Plugin code and has no side effect. Plugin
  output and events remain untrusted data and are validated by the receiver under its own
  contract and permissions.
- Extension Points do not weaken Worker, Event, Message, or tenant isolation boundaries.
  Untrusted Plugin execution remains disabled until ADR 0007 isolation requirements are met.

## Permission

A Permission is a named, scoped authorization to perform an action category on a target
scope. The security policy, permission tuple, categories, and approval rules are defined in
`security-model.md`. This section fixes the domain meaning of permission in relation to
Plugin identity, capabilities, grants, and allowed operations.

### Related concepts

- **Plugin identity**: identifies the contributor of a capability for attribution and
  provenance. It is not a permission and cannot hold or exercise a grant.
- **Capability**: a thing an Agent may use, or a Plugin may contribute through an Extension
  Point. Selecting or possessing a capability grants nothing.
- **Requested permission**: a permission a Plugin declares in its manifest as required for
  a contribution, with a reason and scope. It is a request, not an accepted permission.
- **Granted permission**: an explicit authorization given to an Agent, with a grant source,
  owner, reason, scope, and expiry when temporary, as required by `security-model.md` and
  the Agent configuration contract.
- **Effective permission**: the intersection of what the Agent was granted, what the Plugin
  declares for the contribution, and what current policy allows. It is never wider than the
  narrowest layer.
- **Allowed operation**: a specific action on a specific target that passes the required
  checks at the Agent boundary for the effective permission, operation class, and human
  approval when required. Holding a permission does not allow operations outside its scope
  or every operation the Agent could perform.

### Definition, grant, and enforcement are separate

1. **Definition** names permissions and their action categories and scopes. It is core policy
   work; a Plugin or Agent does not define, modify, or waive the policy by declaring a
   permission.
2. **Grant** gives an Agent a permission through an explicit, reviewable decision by an
   authorized principal. A grant records its owner, source, reason, scope, and any expiry.
   Registering, installing, reviewing, or enabling a Plugin grants nothing. An Agent, a
   Plugin acting for it, or a Worker cannot create, widen, renew, or approve its own grant.
   Any increase in permissions requires a new explicit decision.
3. **Enforcement** checks the effective permission, policy, operation classification, and
   approval at the Agent boundary at operation time, and denies unless the operation is
   explicitly allowed. Enforcement fails closed when a grant, declaration, policy, or check
   is missing, unknown, invalid, or cannot be evaluated. Enforcement never relies on a
   Plugin limiting itself.

### Least privilege and explicit use

- Default is deny. An Agent, Plugin, Extension Point contribution, Event, or Message has
  only the permissions explicitly granted and allowed for the specific operation and scope.
- A Plugin does not automatically receive the full permissions of the Agent that uses it.
  A Plugin declaration cannot add a permission the Agent lacks, and an Agent grant cannot
  make an undeclared Plugin capability allowed. Both are bounded by policy and approval.
- Permission scope and temporary expiry are part of the permission, not suggestions. A
  permission for one target, tool, Event type, or time interval does not authorize another.
- Enabling a Plugin or an Agent grants no permission. Selecting a capability grants no
  permission. Requesting a permission is not approval.

### Behavior of a denied operation

- A denied operation does not execute. It fails closed with no state change and no partial
  side effect.
- The caller receives an explicit denial. The denial must not reveal secrets or grant
  authority, and a Plugin cannot catch a denial and continue through another path or
  fallback.
- A denial does not create, widen, renew, or imply a permission. Repeated attempts do not
  escalate authority.
- Denials and sensitive operations are subject to audit and approval rules in
  `security-model.md` when those controls are implemented (Phase 6).
- The concrete denial error format, permission catalog, identifiers, syntax, role
  hierarchy, grant schema, validation, storage, consent user experience, and runtime
  enforcement mechanism are not defined here. They are separate decisions for Phase 6
  (`p6-permissions`, `p6-approval`, `p6-audit`) and Phase 11 (`p11-permissions`,
  `p11-host`, `p11-tests`).

### Boundary with Workers, Events, and Messages

- A Worker enforces only the permissions of the Agent and Execution it runs; it never adds,
  removes, delegates, or widens permissions for a Plugin or any other subject.
- An Event or Message never carries or grants permission. Possessing an Event, Message, or
  correlation identifier grants nothing, and a Plugin needs explicit permission plus an
  allowed Extension Point to subscribe, read, or publish.
- Plugin identity, permission declarations, and Extension Points do not weaken the
  identity, provenance, fencing, or isolation rules of Workers, Events, or Messages.

## Lifecycle contract

This section is the cross-entity lifecycle contract for Agent. The entity-specific sections
(`## Agent`, `## Task`, `## Schedule`, `## Execution`, `## Worker`, `## Event and Message`,
and `## Plugin`) remain authoritative for each entity's states, fields, triggers, and
effects. This section makes the shared transition rules explicit, provides one complete
transition matrix, and fills only gaps that the entity contracts left unspecified. It adds
no new state to an existing entity and defines no persistence, API, scheduler, worker, or
runtime mechanism.

### Entity lifecycle matrix

The matrix below is the complete list of allowed lifecycle transitions in this domain
model. Detailed preconditions, effects, and fields are in the entity-specific transition
tables referenced above.

| Entity | Initial state | States | Allowed transitions | Terminal state(s) |
| --- | --- | --- | --- | --- |
| Agent | `created` (transient) | `created`, `disabled`, `enabled`, `archived` | `(new) -> created` and `created -> disabled` in one atomic registration; `disabled -> enabled`; `enabled -> disabled`; `disabled -> archived` | `archived` |
| Task | `pending` for a stored Task | `pending`, `queued`, `running`, `succeeded`, `failed`, `cancelled` | `(new) -> pending`; `pending -> queued`; `pending -> cancelled`; `queued -> running`; `queued -> cancelled`; `running -> succeeded`; `running -> queued` (retry); `running -> failed`; `running -> cancelled` | `succeeded`, `failed`, `cancelled` |
| Schedule | `created` (transient) | `created`, `active`, `suspended`, `completed`, `archived` | `(new) -> created` and `created -> active` in one atomic creation; `active -> suspended`; `suspended -> active`; `active -> completed` (one-time only); `active -> archived`; `suspended -> archived`; `completed -> archived` | `archived`; `completed` only allows `completed -> archived` |
| Execution | `created` for a new attempt | `created`, `leased`, `running`, `succeeded`, `failed`, `cancelled` | `(new attempt) -> created`; `created -> leased`; `created -> cancelled`; `leased -> running`; `leased -> failed`; `leased -> cancelled`; `running -> succeeded`; `running -> failed`; `running -> cancelled` | `succeeded`, `failed`, `cancelled` |
| Worker | `starting` | `starting`, `registering`, `ready`, `draining`, `lost`, `stopped` | `starting -> registering`; `registering -> ready`; `ready -> draining`; `ready -> lost`; `draining -> lost`; `draining -> stopped`; `lost -> stopped` | `stopped` |
| Plugin | `discovered` | `discovered`, `verified`, `installed`, `enabled`, `disabled`, `uninstalled` | `(new) -> discovered`; `discovered -> verified`; `verified -> installed`; `installed -> enabled`; `installed -> uninstalled`; `enabled -> disabled`; `disabled -> enabled`; `disabled -> uninstalled` | `uninstalled` |
| Event record | `recorded` on acceptance | `recorded` | none after acceptance; the accepted record is immutable | `recorded` (retained fact) |
| Event delivery (per subscriber) | `Recorded` when available to a matching subscriber | `Recorded`, `Pending`, `Delivered`, `Acknowledged`, `Failed` | `Recorded -> Pending`; `Pending -> Delivered`; `Delivered -> Acknowledged`; `Delivered -> Failed`; `Failed -> Pending` (retry of the same `event_id`) | `Acknowledged` |
| Message | none defined | none defined | none; a Message is an immutable envelope, not a lifecycle entity | not applicable |

Event delivery is a per-subscriber delivery lifecycle, not a change to the accepted Event
record. Failure and retry never create a new Event or a new business operation. Message
addressing, acknowledgement, and delivery mechanics are deferred by the Event and Message
contract; this lifecycle contract defines no Message state machine.

Creation paths are part of this complete matrix. Where an entity contract defines a
transient construction state (Agent and Schedule `created`), the `(new) -> created` step
and the first stored transition commit in one atomic creation or registration operation;
the transient state is never stored or observed. Other creation rows store their initial
state (for example Task `pending`, Execution `created` for a new attempt, and Plugin
`discovered`). Creation never requires an existing stored source entity, and it verifies
atomically that no entity with the same identifier already exists. Plugin lifecycle states
are global to the Plugin record. An Agent's `capabilities` configuration is not a Plugin
lifecycle state and has no row in this matrix; selecting or removing a Plugin capability
for one Agent is an Agent configuration change, not a Plugin transition.

### Terminality and reopening

- A terminal state allows no outgoing transition. `archived` (Agent), final Task states,
  final Execution states, `stopped` (Worker), `archived` (Schedule), and `uninstalled`
  (Plugin) never reopen.
- `completed` (Schedule) is terminal for firing and reopening; only Archive may follow.
  A new occurrence plan needs a new Schedule.
- `recorded` (Event) is immutable and retained. It is not a mutable state that can be
  reopened or overwritten.
- `Acknowledged` Event delivery is terminal for that subscriber and `event_id`; duplicate
  delivery or acknowledgement is harmless and does not add a transition or side effect.
- Repeating completed work requires a new entity: a new Task after a final Task, a new
  Schedule after a completed or archived Schedule, a new Execution attempt for a Task retry,
  a new Worker identity after a stopped or restarted Worker process, and a new lifecycle
  for a Plugin installation after `uninstalled`.
- Permission grants are not a lifecycle state machine in this contract. Their definition,
  grant, expiry, and enforcement are governed by `security-model.md` and `## Permission`.

### Shared transition rules

1. **Valid transition.** A transition is accepted only when the named trigger is
   authorized, every precondition and guard in the matching row is true at the atomic
   commit, and the source condition matches:
   - For a transition between stored states, the stored source state must equal the source
     state of exactly one row in the entity's transition table.
   - For a creation row `(new) -> ...`, there is no stored source state. Creation is
     accepted only when no entity with the same identifier already exists; that
     uniqueness check and the creation commit are one atomic operation, so two concurrent
     creations with the same identifier cannot both succeed.
   - For a transient construction state named by the entity contract (`created` for Agent
     and Schedule), the transition from that transient state is evaluated in the same
     atomic operation that creates or registers the entity. The transient state is never
     stored or observed. Where the entity contract stores the initial state (for example
     Task `pending` from a new Task, Execution `created` for a new attempt, and Plugin
     `discovered` from a new Plugin), the creation row stores that state.
   A missing, false, or unevaluable guard rejects the transition. No partial transition is
   accepted.
2. **Atomicity and effects.** The new state, every field and timestamp required by the
   entity contract, and any domain Event that reports the accepted transition commit in one
   atomic operation when persistence exists (Phase 3). For Task and Execution outcomes, that
   operation also includes the paired transition of the other entity as defined in
   "Cross-entity atomicity: Task and Execution outcomes". The entity state is authoritative;
   failure to deliver an Event never rolls the transition back. A crash or rejection before
   commit leaves the complete previous state. A crash after commit leaves the complete new
   state.
3. **Invalid and unknown states.** A transition whose source state, trigger, or guard does
   not match the stored state is rejected with an explicit domain error that names the
   current state, the requested action, and the unmet condition where known. The stored
   state, timestamps, fields, and related records are unchanged, and no accepted domain
   Event is recorded. A missing, unknown, or uninterpretable stored state is rejected and
   fails closed; it is never read as a default state, and no transition is inferred from it.
4. **Duplicate and repeated requests.** A transition from a state to itself is forbidden for
   every entity. Repeating a request after its transition committed is therefore rejected
   with no state change and no repeated effect. The following are explicit, non-transition
   duplicates governed by their contracts: repeated Event delivery and acknowledgement are
   harmless; a retry uses the same `event_id`; repeated evaluation of the same Schedule
   occurrence is idempotent by `(schedule ID, scheduled occurrence time)`; and a repeated
   cancellation request while cancellation is already pending for a running Task or
   Execution does not record a second cancellation, reset a deadline, or request a second
   state change.
5. **Conflicting and concurrent requests.** Every transition verifies its expected source
   state and guards in one atomic compare-and-set operation at commit. When two transitions
   from the same source state race, at most one commits; the others see the new state and
   fail their source-state or guard check. A stale read by an Agent, Scheduler, Worker,
   dispatcher, or Plugin never authorizes a transition. Where the entity contract defines a
   pending request rather than an immediate state change (cancellation of a running Task or
   Execution), that request coexists with the current state only as specified in that
   contract; the first committed final transition remains authoritative and is never
   overwritten.
6. **Interrupted transitions and recovery.** A transition is all-or-nothing. An interrupted
   transition is either not committed, leaving the source state, or committed, leaving the
   complete target state and required fields. Recovery starts from the last committed state
   and never guesses or replays a partial transition. A caller may retry after an unknown
   outcome, and duplicate rules decide the result from the stored state. Automatic system
   transitions occur only where an entity contract names a system trigger (for example
   Schedule occurrence, Execution timeout or lease expiry, Worker liveness loss, or Event
   delivery retry). The Agent has no automatic transition except `created -> disabled` at
   successful registration; the system never automatically enables, disables, or archives
   an Agent.
7. **Authority and security.** Only the triggers named in the entity contracts may drive a
   transition. Core system triggers are performed by the platform under its policy; a
   Worker-driven Execution transition requires the current lease holder and a valid lease;
   a Plugin cannot directly drive another entity's lifecycle transition. Events, Messages,
   commands, and queries are data and never bypass a transition, guard, permission, or
   approval. Enabling an Agent or Plugin grants no permission; no lifecycle transition
   creates, widens, renews, or waives a permission or approval. Configuration changes that
   add or widen permissions or capabilities and Agent Archive require the human decision
   defined in `## Agent` and `security-model.md`. A Plugin lifecycle transition does not
   weaken Worker, Event, Message, or tenant isolation boundaries.

### Cross-entity lifecycle relationships

- **Agent gates new work, not existing work.** Task creation, Task `queued -> running`, and
  Execution start require the owning Agent to be `enabled` at the atomic commit. A due
  Schedule occurrence creates a Task only when the Agent is `enabled`. Agent Disable/Stop
  blocks new Task assignments and new Execution starts after commit; it does not cancel
  running Tasks or Executions. Stop additionally requests cooperative cancellation under
  the Execution contract. A queued Task stays queued while its Agent is not `enabled` and
  starts no attempt. Archive is allowed only when every owned Task is final and every
  Schedule is non-active.
- **Task and Execution lifecycle coupling.** A Task is `running` exactly while one Execution
  attempt is active; at most one attempt is active for a Task. A Task may have zero or more
  Execution attempts, retries create a new Execution with a new attempt number, and a Task
  final state allows no new attempt. Cancellation accepted for a running Task is a pending
  request until the active attempt reaches a final state; the Task then becomes `cancelled`
  with no output, while the Execution records its actual final state under `## Execution`
  (including `succeeded` or `failed` if it committed before cancellation ended the attempt).
  A final Task or Execution state is never overwritten by a late Worker report, Event, or
  Message. Every paired Task and Execution outcome commits atomically as defined in
  "Cross-entity atomicity: Task and Execution outcomes".
- **Execution and Worker lifecycle independence.** Only the Worker holding the current lease
  may apply Worker-driven Execution transitions. Lease expiry and timeout are system
  triggers that produce final `failed` outcomes; `expired` is not a state. Worker `lost` is
  driven only by the Worker heartbeat and does not itself end a valid Execution lease,
  cancel an attempt, or transfer lease ownership; each Execution remains governed by its own
  `lease_expires_at` and fencing. Worker `draining`, `lost`, and `stopped` never add or
  remove Agent permissions and never make a final Execution non-final.
- **Event and Message boundaries.** Event recording is atomic with the accepted transition
  it reports; delivery is tracked separately and failure never rolls back entity state.
  Replayed, duplicated, late, or out-of-order Events and Messages never reopen a terminal
  state, create a second Task for one Schedule occurrence, start a second active Execution,
  or overwrite a final outcome. An Event or Message never carries or grants permission.
- **Plugin lifecycle.** Plugin lifecycle is global to the Plugin record. `disabled` and
  `uninstalled` Plugins cannot start new extension invocations for any Agent; existing work
  follows the Execution cancellation and fencing rules and is not implicitly cancelled.
  `enabled` makes the Plugin globally active but does not expose all its capabilities to
  every Agent; each Agent's own configuration selects the capabilities available to it.
  Removing a capability from one Agent's configuration affects only that Agent and does not
  change the Plugin state or other Agents; re-enabling a Plugin does not restore removed
  Agent capabilities. `enabled` grants no permission, trust, or execution authority;
  untrusted Plugin execution stays gated by ADR 0007. Plugin lifecycle does not change
  Worker ownership, Event admission, Message rules, or Agent state.

### Cross-entity atomicity: Task and Execution outcomes

The Task coupling invariant (a Task is `running` if and only if exactly one Execution
attempt is active) must hold after every committed outcome, not only at attempt start. The
Execution transition and its corresponding Task transition therefore form one atomic
cross-entity operation. This subsection defines that pairing normatively and adds no state
or transition beyond the entity tables.

| Outcome | Execution transition | Paired Task transition (same atomic commit) |
| --- | --- | --- |
| Attempt start | `(new attempt) -> created` | `queued -> running` (increments `attempts_used`) |
| Success, no cancellation accepted | `running -> succeeded` | `running -> succeeded` (stores the validated output) |
| Retryable failure, no cancellation accepted | `running -> failed` (retryable error kind) | `running -> queued` (sets `next_attempt_at` and a new `queue_seq`) |
| Non-retryable or exhausted failure, no cancellation accepted | `running -> failed` (non-retryable error kind, invalid output, or `attempts_used = max_attempts`) | `running -> failed` |
| Lease expiry before start | `leased -> failed` (`lease_expired`) | `running -> queued` when the Task retry policy classifies the error as retryable, attempts remain, and no cancellation is accepted; otherwise `running -> failed`; `running -> cancelled` when cancellation was accepted |
| Lease expiry while running | `running -> failed` (`lease_expired`) | The same Task disposition as lease expiry before start |
| Timeout | `running -> failed` (`timeout`) | `running -> queued` when the Task retry policy classifies `timeout` as retryable, `attempts_used < max_attempts`, and no cancellation is accepted (sets `next_attempt_at` and a new `queue_seq`); `running -> failed` when the classification is non-retryable or attempts are exhausted; `running -> cancelled` when cancellation was accepted |
| Cancellation before lease acquisition | `created -> cancelled` | `running -> cancelled` (no output) |
| Cancellation while leased | `leased -> cancelled` | `running -> cancelled` (no output) |
| Cancellation while running ends the attempt | `running -> cancelled` | `running -> cancelled` (no output) |
| Worker final outcome commits while cancellation is accepted | `running -> succeeded` or `running -> failed` (actual outcome under `## Execution`) | `running -> cancelled` (no output; the result is not stored as Task output) |

The retryable and non-retryable/exhausted failure rows apply only when no cancellation has
been accepted for the Task. Once cancellation is accepted, the Worker final-outcome row is
the sole paired outcome for a Worker-reported `succeeded` or `failed`: the Task becomes
`cancelled` with no output, and the Execution records its actual final outcome. Every case
has exactly one Task outcome.

Normative cross-entity atomicity rules:

1. **Atomic pair commit.** For every outcome in the table, the Execution transition and its
   paired Task transition, with all required fields and timestamps, commit in one atomic
   operation. Either both transitions commit or neither commits. No outcome is committed by
   one entity alone.
2. **No partial cross-entity outcome.** Neither entity can expose a partially completed
   cross-entity outcome. No stored state, query, Event, or Message can show a Task `running`
   with no active Execution, a final Task with an active Execution, or any Task/Execution
   state pair outside the table and the entity contracts.
3. **Rejected or interrupted operation.** A failed guard, rejected request, or interruption
   before the atomic commit leaves the complete previous committed state of both Task and
   Execution, changes no field on either, and records no accepted domain Event. An
   interruption after the commit leaves both complete target states.
4. **Coupling invariant after every commit.** After every committed outcome, exactly the one
   Task/Execution pair in the matching table row is stored. The Task is `running` if and
   only if exactly one Execution attempt is active, and a final Task has no active
   Execution.
5. **Concurrent outcomes.** Completion, failure, timeout, lease expiry, and cancellation
   race through the same atomic compare-and-set on the Task/Execution pair. Only the first
   atomic commit wins. Later or conflicting requests see the committed states of both
   entities and fail their source-state or guard check. No race can produce contradictory
   final states, such as Task `succeeded` with Execution `failed`, Task `failed` with
   Execution `succeeded`, or two final outcomes for one outcome pair.
6. **Pending cancellation.** Cancellation accepted for a `running` Task is a pending
   request, not a Task transition. It is resolved by exactly one row of the table at the
   atomic commit that ends the attempt; the Task never changes to `cancelled` while its
   Execution stays active.
7. **Late or fenced reports.** A late, stale, fenced, or rejected Worker report, Event, or
   Message cannot apply only one half of a pair. If the pair cannot commit atomically, it is
   rejected and both entities keep their previous committed states.

### Lifecycle invariants

1. Every stored lifecycle entity is in exactly one state defined for that entity. A missing,
   unknown, or corrupt state is rejected and fails closed; it is never mapped to a default.
2. Allowed transitions are exactly those in the entity transition tables and the matrix
   above. Every other transition is forbidden and rejected with no state change.
3. Terminal states have no outgoing transition. Task and Execution final states, Agent
   `archived`, Schedule `archived`, Worker `stopped`, and Plugin `uninstalled` never reopen
   or return to an earlier state.
4. Each accepted transition is atomic with all required fields and timestamps. A rejected,
   failed, or interrupted-before-commit transition leaves the complete previous state and
   creates no accepted domain Event.
5. Guards are evaluated against the current committed state at commit time. A stale read or
   an earlier state value never authorizes a transition.
6. At most one transition from a given source state succeeds in a race. The first atomic
   commit is authoritative; later conflicting requests are rejected and cannot overwrite it.
7. No state transition is a self-transition. A repeated completed request has no second
   effect. Repeated cancellation is one pending request. Repeated Event acknowledgement is
   harmless. Repeated Schedule occurrence evaluation creates at most one Task.
8. The Agent lifecycle gates new work as defined in `## Agent`: an `archived` Agent has only
   final Tasks and non-active Schedules; it cannot be enabled, disabled, assigned Tasks,
   evaluated by Schedules, or changed in configuration, its Schedule records are read-only,
   and its name is reusable only by a new Agent definition with a new `agent_id`.
9. Agent Disable prevents new Task assignments and new Execution starts and does not cancel
   running Executions. Agent Stop adds a cooperative cancellation request. Re-enabling an
   Agent resumes future work only; suppressed Schedule occurrences never form a backlog.
10. A Task is `running` if and only if exactly one Execution attempt is active for it. A
    Task with a final state has no active or future attempt. `attempts_used` never decreases;
    each retry is a new Execution attempt and never exceeds `max_attempts`. Every Task and
    Execution outcome commits as the atomic pair defined in "Cross-entity atomicity: Task
    and Execution outcomes".
11. A Worker-driven Execution transition is valid only from the current lease holder with a
    valid lease and before the attempt is final or timed out. A lease-expired Execution is
    final `failed` with `lease_expired`; it is never `succeeded`, re-leased, or adopted.
12. Worker `lost` detection is independent of any single Execution lease. `lost`, `draining`,
    and `stopped` Workers never grant permissions or widen Agent access; a `stopped` Worker
    has released every capacity slot, and a restarted process gets a new `worker_id`.
13. A Schedule creates at most one Task per occurrence, only while `active` and only when
    the owning Agent is `enabled` at the atomic commit. Suspended, completed, and archived
    Schedules create no new Tasks; missed or suppressed occurrences are recorded, not
    replayed as a batch, and an occurrence suppressed because the Agent was `disabled` or
    `archived` is never converted into a recovery Task. A one-time Schedule enters
    `completed` only after its single occurrence is consumed and cannot reopen.
14. A Plugin in `disabled` or `uninstalled` cannot start a new extension invocation for
    any Agent, and an existing Execution cannot use either state as permission to start
    one. Plugin lifecycle is global to the Plugin record; per-Agent `capabilities`
    configuration is not a Plugin lifecycle state. A globally enabled Plugin does not make
    all its capabilities available to every Agent, removing one capability from one Agent
    affects only that Agent and not the Plugin state, and re-enabling a Plugin does not
    restore removed Agent capabilities. Enablement and capability selection do not grant
    permission, trust, or execution authority; untrusted execution remains gated by ADR
    0007.
15. An accepted Event record is immutable and has state `recorded`. Event recording is
    atomic with the transition it reports when persistence exists; delivery failure never
    rolls back entity state. Event and Message duplication, replay, or late arrival never
    reopens a terminal state, creates a second Task for an occurrence, starts a duplicate
    active Execution, or grants permission.
16. No lifecycle transition grants, widens, renews, or waives a permission or approval. An
    Agent, Plugin, or Worker cannot self-grant; a Worker enforces only the owning Agent's
    permissions; Agent Archive and permission-related configuration changes require the
    human decision defined in `## Agent` and `security-model.md`.
17. A persisted lifecycle state is changed only by an allowed atomic transition. Recovery
    starts from the last committed state and performs no automatic repair or state guess.
    Automatic transitions are limited to the system triggers listed in each entity contract.
18. A paired Task/Execution outcome is all-or-nothing across both entities: both transitions
    commit together or neither commits. No committed outcome leaves a Task/Execution state
    pair that contradicts the coupling invariant or the atomic pairing table.

### Lifecycle decisions and rationale

- **Shared rules with entity-specific detail.** The cross-entity rules and matrix live here,
  while each entity section keeps its detailed guards and effects. This avoids duplicate
  divergent transition tables. The matrix adds no state and removes no accepted transition
  from Agent, Task, Execution, Worker, Event, or Message.
- **Schedule lifecycle completion.** The Schedule section previously had a lifecycle sketch
  but no complete transition table. `created` is defined as transient like Agent `created`,
  so no stored Schedule is left unevaluated and Archive preconditions remain meaningful.
  Stored states are `active`, `suspended`, `completed`, and `archived`. Archive is allowed
  from any non-archived stored state, and a one-time Schedule completes after its single
  occurrence is consumed (Task created, or occurrence recorded as suppressed or
  missed-and-skipped after policy resolution), because such a Schedule has no future
  occurrence and otherwise could remain active forever. Agent-disabled or archived
  suppression takes precedence over run once on recovery; run once on recovery applies
  only to scheduler-downtime misses while the owning Agent is enabled. Rescheduling is not
  a lifecycle transition, is allowed only before completion, and cannot reopen
  `completed` or `archived`.
- **Plugin lifecycle completion.** The existing linear sketch is retained and completed with
  explicit re-enable (`disabled -> enabled`) and direct removal of a never-enabled install
  (`installed -> uninstalled`). Disable is required before uninstall of an enabled Plugin,
  preserving the explicit deactivation step in the existing lifecycle order and avoiding a
  hidden deactivation side effect during uninstall. No `failed` or `updating` state is added;
  verification failures do not advance the lifecycle, and update/upgrade behavior remains
  Phase 11 work. The approved architecture decision of 2026-12-22 fixes the scope: Plugin
  lifecycle is global to the Plugin record, while per-Agent `capabilities` configuration
  controls which Plugin capabilities each Agent may use. No per-association lifecycle
  state, association entity, or new Plugin state is introduced. Deactivating one capability
  for one Agent is an Agent configuration change; global disables affect every Agent; and
  re-enabling a Plugin does not restore capabilities removed from an Agent configuration.
- **Duplicate and race handling.** Self-transitions are rejected as in every existing entity
  contract. Cancellation while running remains a pending request rather than a new state,
  so it does not conflict with the active attempt's final transition. Event acknowledgement
  and Schedule occurrence evaluation keep their existing idempotency rules. Conflicts are
  resolved by the first atomic commit; no new lock or fencing mechanism is defined here.
- **Message has no lifecycle state machine.** The Event and Message contract defines an
  immutable envelope and no Message delivery states. This lifecycle contract does not invent
  Message delivery states; delivery mechanics remain deferred.
- **Preserved accepted choices.** Agent Stop remains `enabled -> disabled` plus cooperative
  cancellation with no `stopped` Agent state; Execution `expired` remains an event leading
  to final `failed`; Worker `lost` does not recover without a new `worker_id`; Plugin
  disable/uninstall does not implicitly cancel existing work; Event delivery failure never
  rolls back entity state.

### Unresolved boundaries and deferred implementation

No unresolved contradiction blocks this lifecycle contract. The following items remain
explicitly outside its decisions:

- Persistence schema, transaction isolation, compare-and-set or locking mechanism, error
  payload format, and repair tooling for a corrupt state belong to Phase 3 (and the API
  phase for error shapes). No automatic repair of an unknown state is permitted before an
  approved repair process exists.
- Schedule occurrence suppression mechanics, rescheduling details, and durable scheduler
  behavior belong to Phase 4. This contract fixes only the lifecycle outcomes and guards.
- Cooperative cancellation, timeout and lease fencing, Worker heartbeats, and runtime
  mechanisms belong to Phase 5.
- Human approval UX, audit storage, and real sandbox/isolation implementation belong to
  Phase 6 and Phase 11. Untrusted Plugin execution remains disabled until ADR 0007 is met.
- Plugin verification-failure record retention, update/upgrade lifecycle, rollback, and
  installation mechanics belong to Phase 11 (`p11-manager`, `p11-host`).
- Event and Message transport, retry counts, acknowledgement timeout, dead-letter or replay
  tooling, delivery cursors, ordering, and storage remain deferred by `## Event and Message`.

## What this document does not decide

- Table names, column types, ORM classes, or migration files.
- Lifecycle persistence, transition enforcement mechanics (compare-and-set, locks, or
  transaction isolation), state repair tooling, or recovery procedures.
- Scheduler library final choice, Schedule rescheduling rules, or durable scheduler mechanics.
- Extension contract format, Plugin update/upgrade lifecycle, or plugin manager mechanics.
- Sandbox technology.
- API endpoint shapes, HTTP status codes, or error payload format.
- Event or Message transport, broker, queue, wire format, delivery guarantee level, event
  type catalog contents, or schema registry technology.
