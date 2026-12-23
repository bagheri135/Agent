# ADR 0018: Durable Task Idempotency

- **Status:** Accepted for implementation task `p4-idempotency`
- **Date:** 2026-12-22
- **Decision owners:** Agent project maintainers

## Context

Minute Scheduler emits due-occurrence intents and Dispatch persists queued Tasks. Scheduler ticks and callback retries may submit the same occurrence repeatedly; application-level pre-checks alone are vulnerable to races and process restarts.

## Decision

1. Persist nullable `idempotency_key` and SHA-256 `idempotency_payload_hash` on Task.
2. Enforce uniqueness of every non-null key with a database partial unique index on SQLite and PostgreSQL.
3. Derive scheduled occurrence keys from Schedule UUID plus the scheduled instant normalized to UTC, with microseconds preserved. Dispatch generates this key automatically for scheduled TaskSubmission values when no caller key is supplied.
4. Permit caller-supplied keys for manual submissions; preserve legacy behavior for manual submissions with no key.
5. Use dialect-native `INSERT ... ON CONFLICT DO NOTHING` as the atomic arbiter. On conflict, read the existing Task: matching payload hash returns that Task; a mismatched hash raises `IdempotencyConflictError`.
6. Hash the immutable submission identity and content, including Agent, task type/version, input document, source kind, Schedule ID, and occurrence instant. A key cannot silently bind to different work.
7. Create the Task and allocate its queue sequence inside the same caller-owned transaction. A duplicate never allocates a new sequence.

## Guarantees and limitations

- At most one persisted Task per non-null key, including concurrent submission races and process restarts, assuming the database unique index and transaction are available.
- Repeated same-key/same-payload submissions return the canonical original Task.
- Same-key/different-payload submissions fail closed.
- This is durable queue-admission idempotency, not exactly-once execution, Worker claim protection, or exactly-once external side effects.
- No scheduler leader lease, catch-up policy, recovery workflow, or Worker runtime is introduced; those belong to their later Roadmap tasks.
