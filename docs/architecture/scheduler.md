# Scheduler Architecture

**Status:** Scheduler architecture established by Phase 4 task `p4-scheduler`; the minute-aligned evaluator and controllable loop are implemented by `p4-minute` in `src/agent/minute_scheduler.py`.  
**Scope:** Define a long-lived scheduling component that operates independently of FastAPI request handling. Durable dispatch, schedule expression support, minute-level behavior is implemented by `p4-minute`; idempotency, concurrency control, crash recovery, and end-to-end/load tests remain separate Phase 4 roadmap tasks.

## Architectural decision

The Scheduler is a dedicated application component with its own process lifecycle. It is not started, stopped, or ticked by an HTTP request, FastAPI dependency, request middleware, or API lifespan callback. The API and Scheduler are separate entry points over the same application configuration and persistence boundary.

Initial deployment is a single local Scheduler process. The design does not assume distributed coordination or permit multiple active schedulers until the explicit concurrency and lease design is implemented and tested.

## Responsibilities and boundaries

The Scheduler owns:
- Loading active Schedule definitions from the application service boundary.
- Evaluating due times using an explicit clock and timezone-aware schedule definitions.
- Producing a due-occurrence intent for the Dispatch Layer.
- Maintaining its own startup, run, graceful-shutdown, and health lifecycle.
- Reporting operational failures without silently treating an occurrence as dispatched.

The Scheduler does not own:
- Task content, Task state, execution attempts, or Worker processes.
- Queue persistence, task claiming, retry policy, or execution.
- Agent configuration or lifecycle transitions.
- HTTP request processing or API server lifecycle.
- Exactly-once guarantees. Occurrence identity and atomic deduplication belong to Dispatch/Idempotency work.
- Cross-process leader election, leases, or distributed locks. These belong to the concurrency task.

The Scheduler must not invoke Agent code or model providers directly. It only asks the Dispatch boundary to record/accept due work. Workers and the future Orchestrator perform execution.

## Process and lifecycle model

```text
             Management API process
             FastAPI / HTTP requests
                      |
               application services
                      |
              shared persistence
                      |
               Scheduler process
            clock + due-time evaluator
                      |
               Dispatch interface
                      |
              durable task queue
                      |
                Worker processes
```

The API process may be unavailable while the Scheduler continues evaluating schedules, provided persistence and the Dispatch boundary are available. Restarting the API must not restart, duplicate, or reset the Scheduler. Restarting the Scheduler must not lose persisted schedule definitions; missed-occurrence replay resumes from the durable per-Schedule cursor specified in [Schedule Occurrence Recovery](schedule-recovery.md).

The Scheduler lifecycle is explicit:
1. **Construct:** validate settings and dependencies; do not start background work as a constructor side effect.
2. **Start:** acquire process-level runtime resources, load active schedules, and establish the evaluation loop.
3. **Run:** evaluate due occurrences and submit them to Dispatch; isolate one schedule's failure so it does not terminate unrelated schedule evaluation.
4. **Stop accepting new work:** on shutdown signal, stop creating new due-occurrence intents.
5. **Drain/close:** finish or safely abandon only in-flight scheduling operations according to the Dispatch contract, release resources, and exit with a bounded shutdown time.

The Scheduler process must expose deterministic run/shutdown methods so tests and a future CLI entry point can control it. It must not create an unmanaged daemon thread from the API process.

## Time model

- All persisted instants are timezone-aware UTC.
- Schedule definitions retain an IANA timezone when wall-clock semantics require one; UTC storage does not erase the source timezone.
- The evaluator receives a clock abstraction rather than calling wall-clock functions throughout domain logic.
- A due occurrence is identified by the Schedule identity plus its canonical scheduled instant/window. The exact occurrence-key and uniqueness contract is owned by the idempotency task.
- Daylight-saving gaps and folds must have explicit policy in the schedule-expression task; no implicit local-time guess is permitted.
- Scheduler wake-up cadence is an implementation detail, not the source of truth. Due-ness is recomputed from persisted definitions after every wake-up and restart.

## Failure isolation and observability

- Invalid or temporarily unreadable schedule data is reported with the Schedule identifier and safe error category; secrets and full configuration payloads must not be logged.
- A failure to persist/accept a due intent is observable; the durable recovery cursor remains unchanged so the occurrence is retried on a later pass. It must not be recorded as successful dispatch.
- The evaluator must use bounded batches and bounded per-cycle work once the Dispatch API is implemented.
- Shutdown is cooperative and bounded. A forced process termination must not corrupt schedule definitions or claim that an unaccepted occurrence was delivered.

## Persistence and deployment boundaries

The existing Agent Registry database/session layer is the persistence foundation, but this task introduces no Schedule table, migration, queue table, or database write path. Those are introduced only by their respective roadmap tasks.

The Scheduler is launched as a separate process using the same configuration source as the API. It must not be coupled to Uvicorn worker count or FastAPI startup hooks. The initial supported topology is one Scheduler process per local Agent installation. Multi-process safety is not claimed until concurrency control is complete.

## Dependency decision

APScheduler 3.11.x is selected as the initial in-process trigger/evaluation engine candidate, behind a narrow adapter owned by the Scheduler. It is not the persistence authority, durable queue, distributed lock, or execution engine. Do not enable its persistent job store or let it execute Agent work directly. The application-owned Schedule definitions and Dispatch contract remain authoritative. Pinning and adding the dependency is deferred until the implementation task demonstrates the required trigger semantics and testability.

## Interfaces to subsequent Phase 4 work

| Roadmap task | Contract supplied by this design |
| --- | --- |
| `p4-dispatch` | Scheduler submits due-occurrence intents through a narrow Dispatch interface; Dispatch owns durable queue admission. |
| `p4-intervals` | Defines interval, cron, one-shot parsing, timezone, DST, and misfire policy. |
| `p4-minute` | Implements UTC minute-boundary polling, completed-minute cutoffs, 60-second target delay, and bounded per-Schedule recovery passes. |
| `p4-idempotency` | Defines stable occurrence keys and atomic duplicate suppression. |
| `p4-concurrency` | Defines process leases, ownership, and safe multi-process behavior. |
| `p4-recovery` | Defines the durable per-Schedule recovery cursor, catch-up policy, and restart semantics. |
| `p4-tests` | Exercises timing, load, concurrency, and recovery end-to-end. |

The minute evaluator emits due-occurrence intents through an injected callback. It does not execute Agent code or claim exactly-once delivery. No later task is implemented or pre-empted by this design.

## Security and operational constraints

- Schedule data is untrusted input and must be validated before evaluation.
- The Scheduler has no broader permissions than required to read active schedules and submit due intents.
- No shell execution, plugin invocation, model call, arbitrary Python callback, or network service is introduced.
- Logs use stable identifiers and safe error categories; credentials and secret-bearing configuration values are excluded.
- The process binds no network listener in this phase.
