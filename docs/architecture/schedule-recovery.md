# Schedule Occurrence Recovery

**Status:** Implementation submitted for Phase 4 task `p4-recovery`.

## Purpose

Recover scheduled occurrences that became due while the Scheduler was stopped or crashed.
The recovery cursor is durable state, separate from the Schedule definition, Task queue, and
Schedule execution lease.

## Cursor contract

- One `schedule_recovery_cursors` row exists per Schedule after its first recovery pass.
- `last_dispatched_at` is the latest occurrence whose synchronous Dispatch callback returned
  successfully. A new cursor starts at the Schedule's `created_at`.
- The Scheduler calculates the next occurrence strictly after the cursor and replays in
  chronological order through the latest completed UTC minute.
- At most 60 occurrences per Schedule are admitted in one tick. Remaining backlog stays
  behind the cursor and is processed on subsequent ticks.
- The cursor advances only after callback success. A failed callback leaves that occurrence
  eligible for the next tick.

## Crash boundaries and idempotency

If the process stops after Dispatch commits but before the cursor update commits, recovery
submits the same occurrence again. Dispatch's existing key, derived from Schedule UUID and
UTC-normalized scheduled instant, returns the original Task rather than allocating another
queue sequence. The callback must therefore be synchronous and durable; an in-memory queue
does not satisfy this contract.

Cursor initialization is insert-if-absent. Advancement is monotonic and uses a database
conflict update on SQLite and PostgreSQL. This prevents a slower concurrent recovery pass from
moving a cursor backwards. Each recovery pass processes each Schedule sequentially.

## Policy and exclusions

There is no age-based cutoff: downtime occurrences are not silently discarded. A backlog
larger than 60 per Schedule per tick drains over subsequent ticks. Suspended Schedules are not
processed while suspended; if reactivated, their unprocessed backlog is replayed from the last
successful cursor. The concurrency lease remains an execution-overlap primitive and is not
reused as a recovery cursor or Scheduler leader lease.

This task does not implement Worker execution, retry policy, heartbeat, global concurrency,
or the separate Phase 4 end-to-end/load test task.
