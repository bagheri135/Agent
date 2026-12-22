# Durable Dispatch and Task Queue

**Status:** Implemented for Phase 4 roadmap task \`p4-dispatch\`; queue admission and persistence are available, while execution and Worker acquisition remain out of scope.

## Responsibilities

The Dispatch Layer accepts a validated Task submission, verifies that its owning Agent is currently enabled, snapshots the Agent's applicable Task defaults, and atomically persists the Task in the database-backed queue.

The Task type catalog is an injected \`TaskTypeValidator\` boundary. Dispatch fails closed when the caller cannot supply a validator that recognizes the requested task type and version. The catalog implementation and executable schemas belong to Phase 5.

## Admission transaction

1. Validate immutable identifiers, source shape, task type/version, JSON-compatible input and its 256 KiB UTF-8 limit, priority, retry policy, and timeout.
2. Resolve priority, maximum attempts, and timeout from explicit Task values, then the owning Agent's \`task_defaults\`, then platform defaults. Persist the resolved snapshot.
3. Read the Agent and its configuration and require the current Agent status to be \`enabled\`.
4. Insert the Task in the transient \`pending\` state.
5. Increment the singleton \`queue_counters\` row using one atomic SQL UPDATE ... RETURNING statement.
6. In the same transaction, transition the Task to \`queued\` and store the allocated \`queue_seq\`.
7. Commit only through the caller-owned \`Database.session_scope()\` transaction. Any failure rolls back both the Task and queue counter increment.

The pending state is never externally visible for a successful enqueue: it exists only inside the admission transaction.

## Durable ordering

- SQLite is the default backend; the migration and SQLAlchemy mapping are also exercised against PostgreSQL 16 in CI.
- The queue sequence is globally increasing and allocated transactionally.
- A partial unique index enforces that no two currently queued Tasks share a \`queue_seq\`.
- Ready queue ordering is priority descending, then \`queue_seq\` ascending (FIFO within each priority).
- The queue is stored in the database; reopening the database does not lose queued Tasks or their order.
- Queue sequence allocation is atomic, but multi-process Worker claiming, leases, fencing, and overlap prevention are not claimed by this task.

## Explicit boundaries

This task does not implement Task execution, Execution records, queue claiming, retries, cancellation, Worker leases, Schedule persistence, Schedule lifecycle validation, occurrence deduplication, or recovery. A scheduled submission can carry its Schedule identity and UTC occurrence instant, but Schedule FK validation and duplicate prevention are deferred to the Schedule and idempotency tasks. Manual and scheduled submissions both require an enabled owning Agent.

The Task type validator is an explicit dependency; the current codebase does not yet provide a production Task type catalog. Phase 5 supplies that catalog and its input/output schemas. No API endpoint or public untrusted submission surface is added.

## Operational use

Call \`DispatchLayer.enqueue(TaskSubmission(...))\` with a caller-owned SQLAlchemy Session and a trusted Task type validator. Use \`DispatchLayer.list_queued()\` for deterministic queue inspection. This method is read-only and does not claim or reserve Tasks.
