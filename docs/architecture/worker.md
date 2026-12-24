# Worker Management Contract

## Scope

This contract defines the local in-process Worker layer (roadmap task `p5-workers`).
Worker lifecycle, capacity, and assignment are implemented in `src/agent/worker.py`.
The AgentRuntime remains responsible for executing one already-queued Task through a
registered, version-specific Task Handler. Dispatch remains responsible for Task
admission and queue ordering. The Worker layer coordinates execution and capacity
without duplicating Runtime responsibilities.

## Worker identity and registration

Every Worker has a `worker_id`. The identifier is a system-generated RFC 9562 UUID
(UUIDv4 default), stored in canonical lowercase form. It is immutable, globally
unique, and never reused. It is a reference key, not a credential.

A Worker is created with `WorkerManager.register_worker(capacity=...)`. Capacity must
be an integer from 1 to 1000. The Worker starts in the `starting` state.

## Lifecycle states and permitted transitions

States: `starting`, `registering`, `ready`, `draining`, `stopped`.

| From | To | Trigger |
| --- | --- | --- |
| `starting` | `registering` | `WorkerManager.start_worker(worker_id)` |
| `registering` | `ready` | `WorkerManager.complete_registration(worker_id)` |
| `ready` | `draining` | `WorkerManager.stop_worker(worker_id)` stops admission |
| `draining` | `stopped` | All active assignments return; drain completes |

Every other transition is forbidden and explicitly rejected with
`InvalidWorkerTransitionError`. `stopped` is terminal.

A Worker is `ready` only after registration completes. A Worker that has not reached
`ready` does not accept work.

## Capacity semantics

- Each Worker declares a maximum number of concurrent Executions (capacity, 1..1000).
- A capacity slot is consumed when a Task is assigned to the Worker and the Runtime
  call for that Task is in flight.
- A slot is released when the Runtime call returns, whether the Task succeeded or
  failed.
- A Worker never runs more attempts than its capacity: assignment requires a ready
  Worker with a free slot.
- Capacity is per Worker, not per Agent.

## Assignment and slot lifecycle

`WorkerManager.assign(task_id)`:

1. It finds the first registered Worker that is `ready` and has a free slot.
2. It reserves one slot for `task_id`.
3. It calls the injected AgentRuntime with `run(task_id, worker_id=worker.worker_id)`; Runtime
   stores this Worker reference on the corresponding Execution attempt.
4. It releases the slot in a `finally` block, whether the call returned or raised.

A rejected assignment (no ready Worker with a free slot, no Runtime injected) raises
`WorkerUnavailableError` and reserves no slot.

## Concurrency guarantees and limitations

- Assignment is synchronous: one Task is in flight per reserved slot.
- Slot accounting is correct under concurrent assignment attempts because candidate
  selection and slot reservation are protected by the manager's reentrant lock; the
  lock is released before Runtime execution. Slot release is also synchronized and notifies drain waiters.
- A Worker with capacity N can have at most N Tasks in flight.
- If no Worker has a free slot, assignment fails deterministically with
  `WorkerUnavailableError`; queued Tasks are not claimed.

## Non-goals and future task boundaries

This contract does not implement heartbeat/liveness, durable leases, lease expiry, timeout or
cancellation policy, retry policy, Worker crash recovery, or graceful shutdown/drain. Durable
Execution history and result persistence are implemented by the p5-results Runtime path.


## Crash recovery (roadmap task `p5-crash`)

The current Runtime/Worker implementation is synchronous and uses a caller-owned SQL
transaction for Task claim, attempt increment, running Execution creation, Handler invocation,
and final outcome. This provides the initial crash-recovery boundary without adding a
persisted Worker registry, heartbeat loop, lease scheduler, or distributed fencing:

- If a Worker process terminates before the caller commits, the database connection is
  dropped and the open transaction rolls back. The Task returns to its prior durable state
  (normally `queued` with its queue sequence intact); the attempt counter and transient
  running Execution row roll back with it. A new process creates a new in-memory Worker
  identity and may claim the Task normally.
- If the transaction committed, the durable Task/Execution outcome is authoritative.
  A committed final Execution is never reopened. Startup must not re-run succeeded or
  terminal failed/cancelled Tasks.
- Recovery is therefore database-transaction recovery, not heartbeat-based process
  detection. There is no durable running lease to expire in this synchronous contract;
  adding leases/heartbeats/fencing would be a separate distributed-worker architecture,
  not required for this local in-process Worker task.
- Handler side effects outside the database transaction are not rolled back. Delivery is
  **at least once** across process crashes: task types with external side effects must be
  idempotent or use an idempotency key. The platform does not promise exactly-once effects.
- The automated crash test simulates abrupt process termination with a `BaseException`
  that bypasses Runtime's normal Handler error classification, verifies the unit of work
  rollback leaves the Task queued and no running Execution committed, then starts a fresh
  Runtime/Worker identity and successfully executes the same Task.

## Boundaries

This recovery rule depends on the current single-process, synchronous transaction model.
Persistent Worker registration, heartbeat/liveness deadlines, renewable Execution leases,
stale-owner fencing, hard process isolation, and multi-process crash coordination are not
introduced by `p5-crash`; they would require a separately scoped architecture change.\n\n
## Graceful shutdown and drain (roadmap task `p5-shutdown`)

`WorkerManager.stop_worker(worker_id, timeout=30.0)` begins graceful shutdown:
- A ready Worker atomically transitions to `draining` under the manager condition lock.
- `draining` is not eligible for assignment, so no new Task enters while shutdown is in progress.
- Existing in-flight Runtime calls are allowed to complete; each `finally` block releases its
  capacity reservation and signals drain waiters.
- Once `occupied == 0`, the Worker transitions to terminal `stopped`.
- The default timeout is 30 seconds. A timeout raises `WorkerDrainTimeoutError` and leaves
  the Worker in `draining`, still refusing new work. Calling `stop_worker` again resumes
  waiting; callers may pass `timeout=None` for an unbounded wait.
- A Runtime/Handler that never returns cannot be forcibly terminated by this in-process
  cooperative drain. Timeout only bounds the caller's wait; it does not kill Handler code.
- Stopping an already stopped or not-ready Worker is rejected; the lifecycle remains fail-closed.
