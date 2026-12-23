# Minute-Level Scheduler and Delay Policy

**Status:** Implemented for Phase 4 tasks `p4-minute` and `p4-recovery`; stable occurrence identity and atomic Dispatch deduplication are specified by `p4-idempotency`.

- UTC minute boundaries and completed-window semantics `(window_start, window_end]`.
- One-minute cadence; target due-intent latency 60 seconds excluding process scheduling delays.
- Enumerate occurrences in the window, bounded to 60 per Schedule per tick.
- `p4-recovery` supersedes the former latest-window-only miss policy: the durable per-Schedule cursor replays all due occurrences through the latest completed minute.
- The callback submits an occurrence to Dispatch. It must not execute Agent code.
- Dispatch creates key `schedule:<schedule UUID>:<scheduled_for UTC ISO timestamp>` and stores it under a database unique index. Repeated tick or callback delivery therefore returns the original Task rather than enqueuing duplicate queue entries, provided the same immutable occurrence payload is submitted.
- This prevents duplicate Task admission for one Schedule occurrence. It does not promise exactly-once Worker execution or exactly-once external side effects.
- Recovery is bounded to 60 occurrences per Schedule per tick; remaining backlog is retained for subsequent ticks. Worker execution and end-to-end/load testing remain separate roadmap work.
