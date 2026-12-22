# ADR 0016: Schedule Trigger Semantics and Timezone Policy

- **Status:** Accepted for Phase 4 `p4-intervals`
- **Date:** 2026-12-22
- **Decision owners:** Agent project technical ownership

## Context

The approved Roadmap requires durable Interval, Cron, and one-time Schedule definitions. The Scheduler design (ADR 0014) requires explicit clocks, UTC instants, retained IANA timezones, and documented DST behavior. Trigger evaluation must be deterministic and independently testable without starting a background process.

## Decision

1. Persist application-owned Schedule definitions in the `schedules` table, linked to exactly one existing Agent through a restrictive FK. Persist the Task type/version and JSON input to be submitted for each occurrence.
2. Support three trigger kinds: Interval, five-field numeric POSIX Cron, and one-time.
3. Interval definitions require an explicit timezone-aware anchor and a positive integer period from 1 second through 365 days. Occurrences are calculated from the original anchor, not from the last polling time.
4. Cron supports numeric fields, comma lists, ranges, and positive steps. Sunday is 0 or 7. If both day-of-month and day-of-week are restricted, they use POSIX OR semantics.
5. Cron definitions retain an IANA timezone. Nonexistent local times in a DST spring-forward gap are skipped. Ambiguous fall-back wall times select only the first occurrence (fold=0).
6. One-time definitions require an explicit-offset ISO-8601 instant and are canonicalized to UTC.
7. The evaluator accepts an explicit aware clock instant and returns the next UTC instant strictly after it. It performs no I/O, dispatch, or execution.
8. No external scheduler dependency is added in this task. A small deterministic evaluator keeps expression semantics testable and does not make APScheduler the persistence or execution authority. The Scheduler runtime may later place a trigger-engine adapter around this contract if it preserves these semantics.

## Consequences

- Schedule definitions survive database and process restarts.
- Trigger semantics are explicit, bounded, and testable with a controlled clock.
- The current Cron grammar is intentionally narrower than Quartz and named-field extensions.
- The first-fold-only DST policy avoids creating two occurrences for one ambiguous wall-clock expression.
- Misfire policy, minute precision, due-occurrence identity, idempotency, runtime polling, dispatch, concurrency, and recovery remain separate Roadmap work.

## Alternatives considered

- **Persist APScheduler job objects:** rejected because the application-owned Schedule contract must remain portable and authoritative.
- **Delegate DST behavior to an unspecified library default:** rejected because gaps and folds must be documented and stable.
- **Allow naive local timestamps:** rejected because they cannot identify a unique instant.
