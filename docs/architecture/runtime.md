# Agent Runtime Contract

## Scope

The Runtime executes one already-queued Task through a registered, version-specific
Task Handler. It owns attempt counting, error classification, and bounded retry scheduling.
Dispatch remains responsible for admission, queue ordering, and filtering retries until their
due time. Scheduler remains responsible for producing due Task submissions. Worker lifecycle
and capacity, durable Execution history, crash recovery, and graceful shutdown remain separate
Phase 5 roadmap tasks. This document also defines the cooperative timeout/cancellation contract.

## Handler contract

A Handler implements:

- `validate_input(input_document)`: validate the input contract and raise on rejection.
- `execute(input_document)`: perform the Task operation and return a JSON-compatible output.
- Optionally, `execute_with_context(input_document, context)`: cooperative execution that
  polls `context.check_cancelled()` at safe interruption points. When this method exists,
  Runtime uses it instead of `execute`.

Handlers are registered explicitly by the pair `(task_type, task_type_version)`. A pair may
be registered only once in a Registry. Resolution is exact; no fallback to another version
or implicit Handler is allowed. The Registry implements Dispatch's existing
`TaskTypeValidator.validate_input(task_type, version, input_document)` protocol, so the same
registered Handler validates admission and execution input.

The Handler contract is an in-process Python interface. A future external Plugin contract
must not be inferred from it.

## Runtime state transition

The Runtime supports this attempt lifecycle:

```text
queued -> running -> succeeded
                  -> queued (retryable failure; delayed)
                  -> failed (permanent failure or attempts exhausted)
                  -> (RuntimeResult: timed_out | cancelled)
```

Only a queued Task whose `next_attempt_at` is absent or due may be claimed. Claiming clears
its queue sequence and retry timestamp, increments `attempts_used`, and changes its state to
running. A successful Handler result is checked for bounded JSON compatibility and stored in
`Task.output_document`; the Task becomes succeeded. A retryable failure with attempts
remaining allocates a fresh global `queue_seq`, sets `next_attempt_at`, and returns the same
Task to queued. A permanent failure or exhausted attempt budget moves it to failed with no
output document. The caller-owned transaction commits the claim and resulting retry/terminal
transition atomically.

The database's existing constraint requires a non-null output document for succeeded Tasks;
therefore JSON null is not an accepted successful output. Output is limited to 262144 UTF-8
bytes, matching the existing Dispatch input bound.

## Transaction ownership

The caller owns the SQLAlchemy Session transaction, normally through
`Database.session_scope()`. Claim, Handler invocation, queue-counter allocation when
retrying, and retry/terminal Task update occur within that transaction. The caller commits
or rolls back the unit of work. This keeps each attempt transition atomic, but it is not a
substitute for durable per-attempt Execution history or external-side-effect idempotency.
Handlers should not assume that a database commit proves an external side effect happened
exactly once.

The Runtime does not commit, roll back, open sessions, or log Handler exception messages.
Its returned result exposes the exception class, stable error kind, and a generic message,
not exception text.

## Retry policy and error classification

The Task's immutable retry policy is snapshotted at admission:
`max_attempts` is the total number of attempts including the first (1..10, default 3);
`retry_base_delay_seconds` defaults to 30; and `retry_max_delay_seconds` defaults to 600.
For retry number k (the first retry is k=1), the delay is
`min(base * 2^(k-1), cap)`. Delays are deterministic, capped, and use no jitter.

The closed error catalog is:

| Error kind | Retryable | Runtime source / meaning |
| --- | --- | --- |
| `timeout` | Yes | `ExecutionTimeoutError`; transient attempt timeout |
| `temporary_unavailable` | Yes | Explicit Handler-raised `RetryableTaskError` |
| `lease_expired` | Yes | Reserved for the Worker lease-expiry path |
| `cancelled` | No | Cooperative cancellation |
| `validation_failed` | No | Handler input or Runtime contract validation |
| `task_type_unknown` | No | No exact registered Handler |
| `output_invalid` | No | Handler output violates the JSON contract |
| `unclassified` | No | Any unknown or unlisted exception; fail closed |

Handlers signal a transient condition only by raising `RetryableTaskError` during execution.
Exceptions raised during input validation are classified as non-retryable validation failures;
exceptions raised during output validation are `output_invalid`. Arbitrary exceptions
during execution are not assumed transient. Permission, approval, policy, safety, and configuration
denials are non-retryable when those error sources are introduced by their owning phases.
Timeout remains distinct from cancellation: timeout may retry; cancellation never does.

When a retry is scheduled, `RuntimeResult.status` is `retry_scheduled` and exposes
`error_kind` and UTC `retry_at`. The Task retains its identity and immutable input.
Dispatch's `list_queued()` returns only Tasks whose retry time is due; Runtime independently
rejects an early direct invocation. Attempts are incremented only when an attempt is claimed.
When `attempts_used == max_attempts`, even a retryable failure becomes final `failed`.

The current model does not persist per-attempt error records; `error_kind` is returned by
Runtime and durable Execution history/error persistence remains the separate `p5-results`
scope. Worker ownership/leases, process isolation, concurrency capacity, crash recovery,
and shutdown draining also remain separate roadmap tasks.


## Timeout and cancellation

`AgentRuntime` accepts optional `timeout_seconds` (positive number or `None`) and an
optional `threading.Event` as `cancellation_event` in its constructor. It constructs an
`ExecutionContext` with a monotonic deadline and cancellation signal for that Runtime
instance. The context exposes `check_cancelled()`,
`cancel()`, `cancellation_event`, and `timed_out`.

A context-aware Handler should call `check_cancelled()` before/after work and within
long-running loops or blocking-operation boundaries. Timeout is classified as retryable:
when attempts remain, Runtime returns `retry_scheduled` with error kind `timeout` and
persists the Task as `queued` with its backoff deadline. When the attempt budget is exhausted,
the result is `timed_out` and the Task is persisted as `failed`. Cancellation is never
retried: Runtime returns `cancelled` and persists the Task as `failed` with no output.
Worker capacity is released by its existing `finally` block when Runtime returns.

**Important limitation:** this is cooperative cancellation, not a hard execution sandbox.
Runtime cannot safely kill arbitrary Python code executing in-process. A legacy Handler that
only implements `execute()` does not poll the context and may run past the deadline; Runtime
can only observe timeout/cancellation after it returns. Hard interruption of arbitrary code
requires a future isolated process/worker contract and is not claimed here. Database
transaction ownership and external side-effect rollback limitations remain unchanged.
