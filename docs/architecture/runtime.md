# Agent Runtime Contract

## Scope

The Runtime executes one already-queued Task through a registered, version-specific
Task Handler. Dispatch remains responsible for admission and queue ordering. Scheduler
remains responsible for producing due Task submissions. Worker lifecycle and capacity,
timeout/cancellation, retry/backoff, durable Execution history, crash recovery, and graceful
shutdown are separate Phase 5 roadmap tasks.

## Handler contract

A Handler implements:

- `validate_input(input_document)`: validate the input contract and raise on rejection.
- `execute(input_document)`: perform the Task operation and return a JSON-compatible output.

Handlers are registered explicitly by the pair `(task_type, task_type_version)`. A pair may
be registered only once in a Registry. Resolution is exact; no fallback to another version
or implicit Handler is allowed. The Registry implements Dispatch's existing
`TaskTypeValidator.validate_input(task_type, version, input_document)` protocol, so the same
registered Handler validates admission and execution input.

The Handler contract is an in-process Python interface. A future external Plugin contract
must not be inferred from it.

## Runtime state transition

The initial implementation supports this single-attempt path:

```text
queued -> running -> succeeded
                  -> failed
```

Only a queued Task may be claimed. Claiming clears its queue sequence, increments
`attempts_used`, and changes its state to running. A successful Handler result is checked
for bounded JSON compatibility and stored in `Task.output_document`; the Task becomes
succeeded. Handler lookup, input validation, execution, or output validation failures result
in failed status and no output document.

The database's existing constraint requires a non-null output document for succeeded Tasks;
therefore JSON null is not an accepted successful output. Output is limited to 262144 UTF-8
bytes, matching the existing Dispatch input bound.

## Transaction ownership

The caller owns the SQLAlchemy Session transaction, normally through
`Database.session_scope()`. Claim, Handler invocation, and terminal Task update occur within
that transaction. The caller commits or rolls back the unit of work. This keeps the initial
state transition atomic, but it is not a substitute for durable per-attempt Execution history
or external-side-effect idempotency. Handlers should not assume that a database commit proves
an external side effect happened exactly once.

The Runtime does not commit, roll back, open sessions, or log Handler exception messages.
Its returned result exposes the exception class and a generic message, not exception text.

## Explicit non-goals

This contract does not implement Worker ownership or leases, process isolation, concurrency
capacity, timeout enforcement, cancellation, retry policy, persisted Execution records,
error persistence, crash recovery, or shutdown draining. Those remain assigned to their
separate Phase 5 roadmap tasks.
