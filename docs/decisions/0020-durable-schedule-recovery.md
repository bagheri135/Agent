# ADR 0020: Durable Schedule Occurrence Recovery

- **Status:** Proposed for implementation task `p4-recovery`
- **Date:** 2026-12-23
- **Decision owners:** Agent project maintainers

## Context

The minute scheduler intentionally evaluated only the latest completed minute. That bounded
normal operation but left occurrences during process downtime unsubmitted. Durable Dispatch
and occurrence idempotency already provide a stable Task identity; Schedule concurrency leases
provide a separate execution-overlap primitive.

## Decision

1. Persist one recovery cursor per Schedule in `schedule_recovery_cursors`.
2. Initialize a new cursor to the Schedule's persisted `created_at`. The cursor represents
   the latest scheduled occurrence successfully handed to the durable Dispatch callback.
3. On every scheduler tick, calculate occurrences strictly after the cursor and up to the
   latest completed UTC minute. Replay them in chronological order.
4. Limit recovery to 60 occurrences per Schedule per tick. If more remain, preserve the cursor
   and report backlog; later ticks continue from the next occurrence. No age-based discard or
   implicit catch-up cutoff is applied.
5. Advance the cursor only after the callback returns successfully. The callback contract is
   synchronous durable admission, not in-memory buffering or execution.
6. A crash after Dispatch commits but before cursor advancement can redeliver the same
   occurrence. The existing Schedule UUID + UTC instant idempotency key must return the
   canonical Task and prevent a second queue entry.
7. Use atomic insert-if-absent and monotonic cursor advancement on SQLite and PostgreSQL.
   A failed callback or cursor write leaves the occurrence eligible for replay.
8. Keep Schedule concurrency leases independent: they govern execution overlap, not
   occurrence admission or recovery.

## Guarantees and boundaries

- Missed occurrences remain recoverable across process restart while their Schedule remains
  active and the database is available.
- Recovery is bounded to 60 admissions per Schedule per tick; backlog is never silently
  discarded, but large backlogs may take multiple ticks to drain.
- At-least-once callback delivery is possible around a crash boundary. Durable Dispatch
  idempotency provides at-most-one Task admission per occurrence key; this is not exactly-once
  execution or external side-effect delivery.
- Suspended Schedules are not processed while suspended; if reactivated, their unprocessed
  backlog is replayed from the last successful cursor. Completed and archived Schedules are
  excluded from active recovery. Recovery does not add Worker claiming, retry execution,
  heartbeat, or end-to-end/load testing.
