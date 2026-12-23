# Schedule Expression and Time Semantics

**Status:** Implemented for Phase 4 roadmap task `p4-intervals`. These definitions are persisted and can be evaluated deterministically; the long-lived Scheduler process and queue dispatch loop remain separate work.

## Persisted Schedule definition

A Schedule belongs to one existing, non-archived Agent and stores the Task type/version and JSON input that will be submitted when an occurrence becomes due. Its status is one of `active`, `suspended`, `completed`, or `archived`. The current service supports validated creation and read/list operations; lifecycle management endpoints are not part of this task.

The `schedules` table stores the trigger kind, canonical trigger document, timezone, Agent FK, Task submission definition, and UTC creation/update timestamps. Trigger documents are validated before persistence. JSON input is finite, JSON-compatible, and limited to 256 KiB UTF-8, matching Dispatch admission's input bound.

## Interval

- Trigger kind: `interval`.
- Required fields: `every_seconds` and `start_at`.
- `every_seconds` is an integer from 1 through 31,536,000 (one year); booleans and non-integers are rejected.
- `start_at` must be an ISO-8601 timestamp with an explicit offset. It is normalized to UTC and acts as the stable interval anchor.
- The next occurrence is the first anchor-plus-N-interval instant strictly later than the supplied clock instant. Calculations do not drift from the time of the last poll.

Example: `{"every_seconds":300,"start_at":"2026-12-22T12:00:00Z"}`.

## Cron

- Trigger kind: `cron`; exactly five numeric POSIX fields: minute, hour, day-of-month, month, day-of-week.
- Supports comma-separated lists, inclusive ranges, and positive steps, including wildcard steps.
- Field bounds: minute 0–59, hour 0–23, day-of-month 1–31, month 1–12, day-of-week 0–7 (0 and 7 both mean Sunday).
- If both day-of-month and day-of-week are restricted, standard POSIX OR semantics apply. If either is a wildcard, the other field controls the day match.
- Cron requires a valid IANA timezone identifier. The timezone is retained with the Schedule; computed occurrence instants are returned in UTC.
- Named month/day aliases, seconds fields, macros, and Quartz-specific syntax are intentionally unsupported.

Example: `{"expression":"*/15 9-17 * * 1-5"}` with timezone `Europe/London`.

### Daylight-saving policy

- Spring-forward gap: a cron wall time that does not exist is skipped; it is not shifted forward.
- Fall-back fold: the first occurrence of an ambiguous local wall time is selected; the second fold is skipped.
- The evaluator converts candidate instants through the IANA zone and validates round trips, rather than silently accepting nonexistent local times.

## One-time

- Trigger kind: `one_time`.
- Required field: `run_at`, an ISO-8601 timestamp with an explicit UTC offset.
- The timestamp is normalized and stored as UTC. It is due once, strictly after the supplied clock instant; after that instant has passed, the evaluator returns no next occurrence.

Example: `{"run_at":"2026-12-22T15:00:00-05:00"}`.

## Evaluator contract

`next_fire_time(kind, trigger_document, timezone, after)` is a pure calculation over an explicit timezone-aware `after` instant and returns either the next UTC instant or `None` for an exhausted one-time trigger. It does not read the system clock, persist a cursor, enqueue a Task, or run Agent code.

Misfire/catch-up policy, minute-level wake-up cadence and tolerance, occurrence identity/idempotency, concurrent Scheduler ownership, crash recovery, and actual due-occurrence dispatch belong to their later Phase 4 tasks. No exactly-once or runtime scheduling guarantee is claimed here.
