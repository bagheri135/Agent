# ADR 0019: Fenced Schedule Concurrency Leases

- **Status:** Accepted for implementation task `p4-concurrency`
- **Date:** 2026-12-22
- **Decision owners:** Agent project maintainers

## Context

Durable Dispatch and idempotency ensure that one logical Schedule occurrence is admitted once, but do not prevent two different occurrences from the same Schedule from executing concurrently. A future Worker must coordinate scheduled Tasks across threads/processes and survive process loss without allowing an expired owner to release a newer owner's lock.

## Decision

1. Enforce one active concurrency lease per Schedule using a dedicated `schedule_concurrency_locks` row whose primary key is `schedule_id`.
2. Bind a lease to both its Schedule and scheduled Task. A Task from another Schedule, or a manual Task, cannot acquire that Schedule's lease.
3. Acquisition is non-blocking. An unexpired lease causes acquisition to return `None`; the caller applies the non-overlap policy by deferring/skipping the contending Task rather than waiting while holding a database transaction.
4. Lease duration defaults to 300 seconds and is configurable from 1 through 86,400 seconds. The caller renews before expiry while work remains active. An expired lease can be atomically taken over.
5. Every successful acquisition receives a random owner token and a monotonically increasing fencing token. Renewal and release require the exact Schedule, Task, owner token, and fencing token; expired leases cannot be renewed, and stale owners cannot mutate a successor's lease.
6. Release expires the row rather than deleting it, preserving fencing-token history across successive owners.
7. SQLite and PostgreSQL use dialect-native `INSERT ... ON CONFLICT DO UPDATE ... WHERE expires_at <= now RETURNING` for atomic acquisition. Database uniqueness, not an application pre-check, arbitrates concurrent contenders.
8. Timestamps are timezone-aware UTC. The service accepts an injectable clock for deterministic tests; production callers must use a synchronized system clock.

## Guarantees and boundaries

- At most one unexpired lease exists per Schedule, including concurrent callers and multiple application processes sharing the database.
- Stale lease handles cannot mutate a newer owner; fencing tokens are available to downstream systems that support fencing.
- This is a Schedule-scoped non-overlap primitive, not a global Agent concurrency limit or a general-purpose distributed mutex.
- It does not claim exactly-once execution, external side-effect fencing unless downstream systems check the fencing token, automatic Task retry, Worker claiming, heartbeat runtime, Scheduler leader election, or crash recovery orchestration.
- A future Worker must acquire before executing a scheduled Task, renew during execution, and release on completion. Broader recovery remains a separate Roadmap task.
