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
- One **Task** has one or more **Execution** attempts.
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
| `capabilities` | list | Selected tools and plugin capabilities the agent may use. Default empty list. No duplicates. |
| `permissions` | list | Explicit permission grants for the agent, following `security-model.md`. Default empty list. |
| `task_defaults` | object | Default policies applied to Tasks owned by this Agent. Default: no overrides. |

Key rules:

- `model_provider`, when present, names the provider and model and may contain non-secret
  parameters only. Provider selection and provider contracts belong to later phases; this
  contract fixes only the ownership and the secret rule. When no provider is configured, all
  non-model behavior must remain possible.
- `capabilities` lists identifiers. An identifier that is unknown when the agent is enabled
  grants nothing; capability resolution follows default deny. Capability selection never
  grants a permission by itself.
- `permissions` grants follow the permission tuple in `security-model.md`. Every grant must
  identify: the subject (the Agent it applies to), the action category, the target scope,
  the grant source (default policy, user grant, or temporary grant), the grant owner (the
  principal that owns and is accountable for the grant, as required by `security-model.md`),
  a reason, and an expiry when the grant is temporary. The default is the empty list, which
  denies all actions. The Agent owns its grants, but ownership gives no authority to
  self-grant: an Agent, a plugin acting for it, or a Worker cannot create, widen, renew, or
  approve a grant for itself. A grant that is unknown, incomplete, or cannot be interpreted
  is rejected and fails closed. The full grant schema and validation belong to task
  `p2-plugin-contract`; this contract fixes attribution, ownership, and the fail-closed rule.
- `task_defaults` is owned by the Agent. Its keys are the task-level defaults named in Phase 0
  (priority, retry limit, timeout). The retry default uses one term and one meaning across
  the model: `max_attempts` is the total number of Execution attempts allowed, including the
  first attempt, so the number of retries is `max_attempts - 1`. The Task retry policy uses
  the same term and meaning (see `## Task`, "Failure and retry"). The value domain and
  platform defaults of the keys belong to task `p2-task`. Until `p2-task` completes, this
  contract fixes only ownership and this term: an absent key means that the Task uses the
  platform default.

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
- Deferred to later phases: permission-grant structure (`p2-plugin-contract`), task default
  value domains (`p2-task`), model provider contracts (Phase 9), secret storage (Phase 6),
  approval workflow and audit storage (Phase 6).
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
- **Plugin**: an Agent may use only capabilities from enabled Plugins that its permissions
  allow.

### Agent vs. worker

An Agent is a stored definition: who the actor is and what it may do. A Worker is a runtime
process: where and when an execution attempt runs. Different agents can run on the same
worker, and one agent can have executions run by different workers over time. Worker identity
is never used to grant agent permissions, and agent identity is never used to avoid worker
resource limits.

## Task

A logical unit of work assigned to an agent.

### Task identity

- Stable task ID.
- Owning agent ID.
- Optional source reference: schedule ID and occurrence time, or a manual request.
- Creation and update times.

### Input and output

- Input: structured data for the work, plus a task type or handler name.
- Output: structured result data defined by the task type.
- Both are versioned by the task type. A task record does not embed secrets.

### Task lifecycle

```text
  pending -> queued -> running -> succeeded
                    |   |
                    |   +-> failed -> queued (retry) | failed (final)
                    +-> cancelled
  any non-final state -> cancelled
```

- **Pending**: defined but not ready to dispatch.
- **Queued**: ready and waiting for a worker.
- **Running**: at least one execution attempt is active.
- **Succeeded**: a final attempt succeeded.
- **Failed (final)**: attempts are exhausted or the error is not retryable.
- **Cancelled**: stopped by user or system action.

### Assignment

- A Task belongs to exactly one Agent.
- A queued Task is acquired by any worker that can run that agent's task type, subject to
  permissions and concurrency limits.

### Priority

- Priority is an ordered value attached to the Task.
- Higher priority Tasks are dispatched before lower priority Tasks among ready work.
- Priority never bypasses permissions or human-approval rules.
- The scheduling policy among equal priorities is a Phase 2+ design decision.

### Failure and retry

- A Task has a retry policy: `max_attempts`, optional delay between attempts, and a list of
  non-retryable error kinds.
- `max_attempts` is the total number of Execution attempts allowed, including the initial
  attempt. It is an integer of at least `1`. The number of retries after the first attempt
  is `max_attempts - 1`; a value of `1` means no retry.
- Retry is a property of the Task. Each retry creates a new Execution attempt.
- A non-retryable error fails the Task immediately.
- The Agent default `task_defaults.max_attempts` and the Task's `max_attempts` use this same
  term and meaning. An Agent default applies only when the Task does not set its own value.
  The exact value domain and platform default belong to `p2-task`.

### Relationship with executions

- A Task has one or more Executions over its life.
- Exactly zero or one Execution is active at a time for one Task.
- A Task's final result is the result of its successful or final failed Execution.

## Schedule

A time-based or recurring rule that determines when work should be created or dispatched.

### One-time schedules

- Fires once at a specified time for one Agent.
- Creates one Task, then becomes completed unless suspended or rescheduled.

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
  and no backlog is formed.

### Duplicate prevention

- The pair (schedule ID, scheduled occurrence time) is unique. Creating a Task for an
  occurrence is idempotent; a repeated evaluation of the same occurrence must not create a
  second Task.
- Duplicate prevention survives restarts because it is stored, not held only in memory.

## Execution

A concrete execution instance or attempt of a task.

### Execution identity

- Stable execution ID.
- Task ID and attempt number (starting at 1).
- Worker ID that ran it, when assigned.

### Execution lifecycle

```text
  created -> leased -> running -> succeeded
                  |              |-> failed
                  |              |-> cancelled
                  +-> expired (lease lost) -> failed (retryable)
```

- **Created**: attempt exists, not yet assigned.
- **Leased**: assigned to a worker with a lease that must be renewed.
- **Running**: the worker started the attempt.
- **Succeeded**, **Failed**, **Cancelled**: final states.
- **Expired**: the worker stopped renewing the lease; treated as a failed attempt.

### Start and completion times

- Record scheduled time (when applicable), created time, lease time, start time, completion
  time, and last heartbeat time in UTC.

### Result and error handling

- A successful Execution stores the structured result.
- A failed Execution stores an error kind, a short safe message, and optional diagnostic
  reference. It must not store secrets or credentials.
- Large results are referenced by a stored artifact reference; the retention policy in
  `data-retention-and-recovery.md` applies.

### Retry semantics

- A failed attempt is retryable when the error kind is retryable and the Task's
  `max_attempts` is not reached (the total attempt count, including the first attempt).
- The Task decides the next step: queue a new attempt or mark the Task failed.
- An Execution attempt is never reused. Each retry is a new Execution.

### Cancellation

- A user or the system can request cancellation of a Task or an Execution.
- A running attempt receives a cooperative cancellation signal and a timeout before forced
  termination is considered.
- The final state is recorded as `cancelled`, with who requested it and when.

### Execution history

- Execution records are append-only in terms of outcome: a final state never changes back to
  a non-final state.
- History is persistent and retained even after the Task ends (see retention policy).
- History is the source for monitoring, audit, debugging, and recovery checks.

## Worker

A runtime process or execution component that performs assigned executions.

### Worker lifecycle

```text
  started -> registering -> ready -> draining -> stopped
                                 \-> lost (heartbeat timeout) -> stopped
```

- **Started**: the process is up.
- **Registering/Ready**: registers identity, capabilities, and concurrency limit.
- **Draining**: stops acquiring new work and finishes active attempts.
- **Lost**: heartbeats stopped and the lease timed out.
- **Stopped**: process ended.

### Task acquisition

- A worker acquires an Execution by leasing a queued attempt atomically.
- A lease grants temporary ownership for a fixed duration and is renewable.
- A queued attempt is leased to at most one worker at a time.

### Concurrency limits

- Each worker declares a maximum number of concurrent Executions.
- A worker never runs more attempts than its limit, even if more are available.
- Resource limits (CPU, memory) belong to the worker process, not to the agent definition.

### Heartbeats and leases

- A running worker sends periodic heartbeats.
- Each lease has an expiry time. The worker renews the lease before it expires.
- Heartbeat and lease intervals are configuration values, not hard-coded constants.

### Failure detection

- A lease that is not renewed before expiry is expired by the system.
- An expired Execution becomes a failed attempt with a retryable error kind.
- A worker that misses heartbeats is marked lost and stops receiving new work.

### Recovery after unexpected termination

- On worker restart, the worker gets a new worker identity. Old in-flight attempts are not
  adopted silently.
- Attempts whose leases expired are offered to available workers under the Task retry policy.
- If an attempt could have produced side effects, the task type must be idempotent or use an
  idempotency key. The platform does not assume exactly-once side effects.

### Worker identity vs. agent identity

- Worker identity: the runtime process, its host, its concurrency, and its health.
- Agent identity: the actor that owns the task and its permissions.
- Permissions are checked against the Agent and the execution request, never against the
  Worker.
- A compromised or misconfigured Worker cannot widen an Agent's permissions.

## Plugin

An independently installable extension package that contributes capabilities to Agent.

### Plugin identity and version

- Stable plugin identifier (namespaced, for example a reverse-domain style name).
- Semantic version: major, minor, patch.
- Publisher information without requiring a centralized marketplace in early phases.

### Manifest

Every plugin declares a machine-readable manifest that includes:

- Identity, version, and description.
- Supported platform and Agent extension-contract version range.
- Contributions: tools, task types, model providers, event subscribers, API extensions.
- Required permissions, each with a reason.
- Dependencies on other plugins with compatible version ranges.
- Entry points that the core loads.

### Compatibility

- A plugin declares which extension-contract versions it supports.
- The core refuses to load a plugin whose contract requirement is not satisfied.
- Major contract changes require a new contract version; old contracts stay supported for a
  documented window.

### Contributions

- Plugins contribute capabilities and tools but do not modify core tables or core state
  directly.
- All contributions go through the extension contract and are subject to Agent permissions.

### Permissions

- A plugin declares required permissions; it receives no permissions that are not granted.
- Granting permissions to an Agent that uses a plugin capability is an explicit,
  reviewable decision.
- Plugin permissions cannot exceed the agent's effective permissions.
- Permission declarations are visible before activation and recorded in audit history.

### Dependencies

- Plugin dependencies are declared with version ranges and resolved before activation.
- Conflicting or missing dependencies block activation with a clear error.
- Third-party Python package dependencies of a plugin are part of the dependency risk review.

### Lifecycle

```text
  discovered -> verified -> installed -> enabled -> disabled -> uninstalled
```

- **Discovered/Verified**: manifest read, compatibility and integrity checked.
- **Installed**: files and metadata stored; not yet able to run.
- **Enabled/Disabled**: active or inactive without deleting metadata.
- **Uninstalled**: files removed; historical audit records remain.

### Relationships with agents and tools

- Agents use plugin capabilities only through the Tool Registry and extension contract.
- A disabled or uninstalled plugin stops contributing tools immediately.
- OS-level isolation requirements for untrusted plugins are defined in ADR 0007 and
  `security-model.md`. No plugin execution exists today.

## What this document does not decide

- Table names, column types, ORM classes, or migration files.
- Scheduler library final choice.
- Extension contract format.
- Sandbox technology.
- API endpoint shapes.
