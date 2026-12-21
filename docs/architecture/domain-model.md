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

### Responsibilities

- Represent a distinct actor with a stable identity and its own configuration.
- Hold the capabilities and permissions granted to that agent.
- Own its Task definitions and their default policies.
- Stay deterministic: an agent that runs routine jobs must work without a model provider.

### Configuration

- Identity: stable ID, name, description.
- Execution mode: deterministic, model-assisted, or mixed. A model provider is optional and
  configured explicitly.
- Capability selection: which tools and plugins the agent may use.
- Permission set: explicit permissions granted to the agent (see `security-model.md`).
- Default policies: task priority, retry limits, timeout limits.
- Configurable settings are stored as data, not hard-coded in source code.

### Lifecycle

```text
  created -> disabled -> enabled -> archived
```

- **Created**: the definition exists but the agent is not usable.
- **Enabled**: tasks may be assigned to and executed by this agent.
- **Disabled**: no new tasks are dispatched; existing records remain.
- **Archived**: read-only and hidden from active use; retained for history.

The lifecycle of the definition is independent of any running process. No Agent Runtime is
implemented yet.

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

- A Task has a retry policy: maximum attempts, optional delay between attempts, and a list of
  non-retryable error kinds.
- Retry is a property of the Task. Each retry creates a new Execution attempt.
- A non-retryable error fails the Task immediately.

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

- **Active**: due occurrences create Tasks.
- **Suspended**: no new Tasks are created; state is kept; activation resumes future
  occurrences without creating backlog tasks unless explicitly requested.
- **Archived**: kept for history and no longer evaluated.

### Missed executions

- If the scheduler was down when an occurrence was due, the missed occurrence is recorded as
  missed.
- Default handling: do not run missed occurrences automatically. The policy per Schedule is:
  skip, or run once on recovery. Never silently run a burst of all missed occurrences.
- Every skipped or coalesced occurrence is recorded for audit.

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

- A failed attempt is retryable when the error kind is retryable and the Task's maximum
  attempts is not reached.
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
