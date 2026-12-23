# Minute-Level Scheduler and Delay Policy

**Status:** Implemented for Phase 4 roadmap task `p4-minute`. The Scheduler has a controllable minute-aligned evaluation loop; durable occurrence deduplication and restart catch-up remain later tasks.

## Cadence and precision

- The scheduler waits for the next UTC minute boundary and evaluates the most recently completed one-minute window.
- Window semantics are `(window_start, window_end]`; an occurrence exactly at the left boundary belongs to the previous window, and an occurrence at the right boundary belongs to the current one.
- Target wake-up cadence is 60 seconds. Normal dispatch intent delay is therefore at most one polling period (60 seconds), excluding OS/process scheduling delays.
- Interval schedules are evaluated for every occurrence within the minute, not just the first. A hard safety cap of 60 occurrences per Schedule per tick prevents pathological/unbounded per-cycle work. A Schedule exceeding this cap is reported as an isolated per-Schedule error.
- Cron and one-time behavior continue to use the canonical evaluator and its timezone/DST contract.

## Lateness and missed windows

- The tick evaluates only the latest completed minute window; it does not replay older windows after a long process pause or restart.
- If the process wakes late, the current clock is rounded down to the UTC minute and that latest window is evaluated. Older occurrences are skipped rather than silently enqueued as a burst.
- This is a **skip-old-windows** policy for this task, not a recovery guarantee. The later `p4-recovery` task owns durable catch-up and explicit missed-job recovery.
- Schedule evaluation errors are isolated: one invalid or failing Schedule increments the error count and is logged with its Schedule ID; other active Schedules continue.

## Boundaries and guarantees

- The scheduler receives a timezone-aware clock; naive timestamps are rejected. Internal instants and polling boundaries are UTC.
- The tick emits due-occurrence intents through a callback. The callback is responsible for handing the intent to the Dispatch boundary and must not run Agent code directly.
- This task does not claim exactly-once delivery. Repeated/manual tick calls may emit the same occurrence again; stable occurrence keys and atomic duplicate suppression belong to `p4-idempotency`.
- The scheduler is a separate controllable process component and is not attached to FastAPI request handling or API lifespan.
- Queue persistence is provided by the existing Dispatch layer; this evaluator does not create an in-memory task queue or change the database schema.

## Verification

Automated tests use a real migrated SQLite database and persisted Schedule definitions to verify minute-window boundaries, multiple interval occurrences in a tick, the latest-window-only lateness policy, and timezone-aware clock enforcement. End-to-end dispatch, idempotency, load, concurrency, and restart recovery remain assigned to later Phase 4 tasks.
