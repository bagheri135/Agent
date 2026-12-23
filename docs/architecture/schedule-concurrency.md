# Schedule Concurrency and Fenced Leases

## Policy

The current concurrency policy is **one active scheduled Task per Schedule**. Different Schedules may execute concurrently. Manual Tasks are not governed by this Schedule-scoped policy. There is no global Agent-wide concurrency cap in this task.

A contender never blocks inside a database transaction: `ScheduleConcurrencyService.acquire()` returns a lease when it wins, or `None` while another unexpired lease exists. The caller must defer or skip the contending scheduled Task according to the Worker runtime policy; this implementation does not silently mark a Task failed or cancelled.

## Lease lifecycle

- The lease row is keyed by `schedule_id` and references the owning scheduled `task_id`.
- Default duration is 300 seconds; accepted range is 1–86,400 seconds.
- The owner renews before expiry while execution remains active. Expired leases cannot be renewed.
- A new owner can take over an expired lease atomically. Every successful acquisition increments the fencing token.
- Release expires the row and preserves its fencing history. Release/renewal require the current owner token and fencing token; stale handles cannot affect a successor.
- The service is transaction-scoped. Callers must commit successful acquire/renew/release operations using the surrounding `Database.session_scope()`.

## Database correctness

SQLite and PostgreSQL use a single dialect-native upsert with an expiry predicate and `RETURNING`; there is no read-then-write race. The Schedule primary key is the uniqueness arbiter. The lock table's Task and Schedule foreign keys prevent orphaned or cross-Schedule ownership.

## Integration boundary

This milestone provides the persistence primitive only. The future Worker runtime must acquire the Schedule lease before running a scheduled Task, renew it while active, pass the fencing token to downstream resources that support fencing, and release on terminal completion. Worker claiming, automatic heartbeat loops, retry/defer state transitions, exactly-once external effects, and recovery orchestration are not added here.

See [ADR 0019](../decisions/0019-schedule-concurrency-leases.md) for the accepted design.
