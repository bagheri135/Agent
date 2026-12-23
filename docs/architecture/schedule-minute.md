# Minute-Level Scheduler and Delay Policy

**Status:** Implemented for Phase 4 task `p4-minute`; stable occurrence identity and atomic Dispatch deduplication are now specified by `p4-idempotency`.

- UTC minute boundaries and completed-window semantics `(window_start, window_end]`.
- One-minute cadence; target due-intent latency 60 seconds excluding process scheduling delays.
- Enumerate occurrences in the window, bounded to 60 per Schedule per tick.
- Latest-window-only after late wakeups; older missed windows are not replayed here.
- The callback submits an occurrence to Dispatch. It must not execute Agent code.
- Dispatch creates key `schedule:<schedule UUID>:<scheduled_for UTC ISO timestamp>` and stores it under a database unique index. Repeated tick or callback delivery therefore returns the original Task rather than enqueuing duplicate queue entries, provided the same immutable occurrence payload is submitted.
- This prevents duplicate Task admission for one Schedule occurrence. It does not promise exactly-once Worker execution or exactly-once external side effects.
- Durable catch-up, concurrency/leases, Worker execution, and end-to-end recovery remain later roadmap tasks.
