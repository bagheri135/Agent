# Durable Dispatch and Task Queue

**Status:** Implemented for Phase 4 task `p4-dispatch`; occurrence-level idempotency is added by `p4-idempotency`.
Dispatch validates a submission, verifies its owning Agent is enabled, snapshots applicable defaults, and atomically persists a Task into the database-backed queue.

## Idempotency contract

- Every scheduled occurrence has a deterministic key: `schedule:<canonical UUID>:<UTC scheduled_for ISO timestamp>`. Dispatch generates it automatically when a scheduled submission omits an explicit key.
- Manual callers may supply an idempotency key. Keys are bounded to 200 characters; absent keys intentionally preserve legacy non-idempotent manual admission.
- A database-enforced unique partial index on non-null keys is the concurrency-safe authority. SQLite and PostgreSQL use `INSERT ... ON CONFLICT DO NOTHING`; the winner persists the Task and allocates queue sequence in the same caller-owned transaction.
- A repeat with the same key and same immutable submission fingerprint returns the original Task record and does not allocate a second queue sequence or queue row.
- Reusing a key for a different submission fingerprint raises `IdempotencyConflictError`; it never silently aliases distinct work.
- Fingerprints cover Agent, task type/version, input JSON, source kind, Schedule ID, and canonical scheduled instant. Runtime state, retry count, queue position, and generated Task ID are excluded.
- Unique-key suppression is atomic across concurrent Dispatch calls and database-backed across process restarts. It is an at-most-one admission guarantee per key, not exactly-once execution or external side-effect semantics.

## Admission and queue ordering

1. Validate identifiers, source shape, task type/version, JSON input, and policy values.
2. Resolve priority, attempts, timeout from submission, Agent defaults, then platform defaults.
3. Require the owning Agent to be enabled.
4. Insert Task with idempotency key and immutable payload fingerprint; duplicate same-key/same-payload requests return the existing row.
5. For a newly inserted Task, atomically allocate the queue sequence and transition pending to queued in the same transaction.
6. Commit through caller-owned `Database.session_scope()`; errors roll back the Task and counter increment together.

Queue ordering remains priority descending then queue sequence ascending. `list_queued()`
excludes Tasks whose `next_attempt_at` is in the future; a retry becomes visible when its
UTC backoff expires. Runtime independently checks due time before claiming, so direct Worker
assignment cannot bypass backoff. A retry retains the same Task identity and immutable input
and receives a fresh queue sequence. Idempotency does not add Worker leases, recovery, or
external exactly-once guarantees.