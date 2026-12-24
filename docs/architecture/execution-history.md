# Execution History and Result Persistence

**Status:** Implemented by roadmap task `p5-results` on the current feature branch; pending independent review and exact-SHA validation.

## Ownership and identity

An `Execution` is one attempt to perform one logical `Task`. The Task remains the
authoritative owner of its immutable input, retry policy, logical status, and final output.
Every claimed attempt creates a distinct Execution row:

- `execution_id`: system-generated UUIDv4, immutable primary key.
- `task_id`: immutable foreign key to the owning Task.
- `attempt_number`: the Task's incremented `attempts_used` value; unique per Task and starts at 1.
- `worker_id`: the in-process Worker's UUID when execution is assigned through WorkerManager;
  nullable for direct Runtime calls that have no Worker assignment.
- `state`: `running`, `succeeded`, `failed`, or `cancelled` in the current synchronous
  Runtime path.

A partial unique index permits at most one `running` Execution per Task. A unique constraint
on `(task_id, attempt_number)` prevents attempt-number reuse.

## Input, result, and error

The Task's `input_document` is the durable input source. It becomes immutable when the Task
is queued; every retry references the same Task and therefore consumes the same input. The
input is not redundantly copied into every Execution row.

A successful Execution stores its structured output in `result_document`. In the same
caller-owned database transaction, Runtime copies that result to `Task.output_document` and
moves the Task to `succeeded`. Result JSON is limited to 1 MiB UTF-8 encoded, matching the
Task contract; input remains limited to 256 KiB.

A failed Execution stores one safe `error_document` with `error_kind`, a generic
non-sensitive `message`, UTC `occurred_at`, and `source` (`worker_reported`,
`system_detected`, or `validation`). Raw exception messages and payload values are never
persisted. A cancelled Execution has no result or error document; it records cancellation
time and the Runtime component as the requester because this Runtime interface has no actor
identity.

The database check constraint enforces the outcome shape: a successful row has a result and
no error; a failed row has an error and no result; a cancelled row has cancellation metadata
and neither result nor error. A running row has no final outcome fields.

## Timing

- `created_at` and `started_at` are UTC timestamps captured when the attempt is claimed.
- `finished_at` is the UTC timestamp captured when Runtime finalizes the attempt.
- `duration_ms` is measured from a monotonic clock, not by subtracting wall-clock timestamps.
  It represents active Runtime execution time and is non-negative.
- Retry waiting time is not included in an attempt duration; each retry has a new Execution
  and a new duration.

## Atomicity and append-only outcomes

Task claim, attempt increment, Execution creation, Handler invocation, Execution finalization,
Task output or retry transition, and queue-counter allocation for a retry share the caller's
SQLAlchemy transaction. A committed attempt therefore has one durable final outcome. A process
termination before commit rolls the claim and Execution row back together; recovery of a killed
process is a separate `p5-crash` task.

Final Execution rows (`succeeded`, `failed`, `cancelled`) cannot be updated through the
SQLAlchemy ORM, and Execution rows cannot be deleted through the ORM. The schema also enforces
unique attempt identity, one active attempt per Task, valid outcome shape, non-negative
duration, and timestamp order. Retention deletion requires a future explicit, approved
retention workflow; it is not part of this task.

A retry always creates a new Execution row with the next attempt number. It never reopens or
rewrites a prior attempt. The Task alone decides whether a retry is allowed and stores the
final output only after a successful attempt.

## Boundaries

This task persists synchronous Runtime attempts and their outcomes. It does not add durable
Worker leases, heartbeat timestamps, a persisted Worker registry, hard process termination,
crash recovery, diagnostic log streams, large-artifact storage, a query API, or automated
retention/deletion. Those remain governed by their existing roadmap tasks and architecture
contracts.


## Crash recovery (p5-crash)

Runtime claim and Execution history are in the same caller-owned transaction as the
Handler call and final Task transition. A process death before commit rolls the whole
attempt back, leaving the Task queued and the prior attempt count unchanged. There is no
committed in-progress Execution to reconcile in this synchronous path. After restart, a new
Runtime can claim it again. This is at-least-once execution for non-transactional Handler
side effects; idempotency is required where duplicate effects are unsafe. See
`docs/architecture/worker.md` for the crash contract and test evidence.
