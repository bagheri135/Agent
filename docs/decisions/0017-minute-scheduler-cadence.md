# ADR 0017: Minute Scheduler Cadence and Delay Policy

- **Status:** Accepted for implementation task `p4-minute`
- **Date:** 2026-12-22
- **Decision owners:** Agent project maintainers

## Context

Persisted Interval, Cron, and one-time Schedule definitions are implemented, along with deterministic next-occurrence calculation and the durable Dispatch queue. The project now needs a precise minute-level polling and lateness contract before occurrence idempotency, multi-process coordination, and crash recovery are implemented.

The Roadmap specifies minute-level scheduling and delay behavior but gives no numeric tolerance. This ADR records the selected values before their tests.

## Decision

1. Poll on UTC minute boundaries with a target cadence of 60 seconds.
2. Each tick evaluates the latest completed minute window `(start, end]`. Normal due-intent latency target is no more than one polling period (60 seconds), apart from OS/process scheduling delays.
3. Emit every occurrence in the evaluated minute. Bound evaluation to 60 occurrences per Schedule per tick; exceeding the cap is an isolated Schedule error.
4. If the process pauses or wakes late, evaluate only the latest completed window. Do not replay older windows or create a burst of stale due intents. This is a skip-old-windows policy; durable catch-up belongs to `p4-recovery`.
5. Isolate errors per Schedule and continue evaluating the remaining active definitions.
6. Use timezone-aware UTC clock values and the existing canonical Interval/Cron/one-time evaluator.
7. Emit due-occurrence intents through an injected callback; the callback must hand off to Dispatch and must not execute Agent code.
8. Exactly-once delivery is not claimed. Stable occurrence keys and atomic duplicate suppression belong to `p4-idempotency`.

## Consequences

- Minute precision and delay behavior are deterministic and testable without attaching the Scheduler to FastAPI.
- Sub-minute Interval triggers are enumerated within a minute, subject to the per-tick cap.
- Restart catch-up, older-window recovery, duplicate suppression, concurrent Scheduler ownership, and end-to-end Worker execution remain out of scope.
- The current implementation is a controllable scheduler component; production CLI/service wiring and full Dispatch/idempotency integration remain dependent on later Scheduler/Phase 4 work.

## Verification

`tests/test_minute_scheduler.py` exercises real persisted SQLite Schedule records, minute-window boundaries, all occurrences within a tick, latest-window-only behavior, and rejection of naive clock values.
