# ADR 0014: Scheduler Process Boundary and Lifecycle

- **Status:** Accepted for Phase 4 design
- **Date:** 2026-12-22
- **Decision owners:** Agent project technical ownership

## Context

The approved roadmap introduces recurring and one-time scheduled work. The Management API is an HTTP request/response process, while scheduling is continuous background work that must continue independently of request volume, API restarts, and Uvicorn worker lifecycle. The project is local-first and starts as a modular monolith; introducing a message broker or microservices would add unnecessary operational dependencies.

The Scheduler must also remain distinct from Task persistence, durable dispatch, Worker execution, idempotency, concurrency coordination, and recovery. Those are separate roadmap tasks with separate acceptance evidence.

## Decision

1. The Scheduler runs as a dedicated long-lived process, separate from the FastAPI process and its lifespan.
2. Its responsibilities are limited to evaluating persisted Schedule definitions and submitting due-occurrence intents through a narrow Dispatch interface.
3. It does not execute Agent code, invoke model providers, run plugins, own Task/Execution state, or implement Workers.
4. The initial supported topology is one Scheduler process per local installation. Multi-process operation is unsupported until explicit lease/concurrency controls are implemented.
5. Scheduler construction has no background side effects. Start, run, graceful shutdown, and resource release are explicit and testable lifecycle operations.
6. The application-owned Schedule definitions and future durable Dispatch layer remain authoritative. APScheduler 3.11.x is the selected initial trigger-engine candidate behind an adapter, not the persistence, queue, locking, or execution authority. The dependency is not added by this design-only task.
7. Clock and time-zone behavior must be explicit and injectable. UTC is used for persisted instants; wall-clock schedules retain an IANA timezone. DST and misfire policies are specified in the dedicated schedule-expression and minute-level tasks.
8. The Scheduler introduces no network listener and uses least-privilege access to schedule reads and Dispatch admission.

## Consequences

- API requests and API restarts cannot control Scheduler progress.
- Scheduler can be run and tested independently with deterministic lifecycle control.
- Durable dispatch, exactly-once effect, multi-process safety, and crash catch-up are not claimed by this ADR; they remain explicit future roadmap acceptance criteria.
- A dedicated process entry point and operational supervision are required when the Scheduler runtime is implemented.
- APScheduler remains an implementation candidate behind an adapter; a future implementation review may reject it if it cannot meet the approved time semantics and deterministic tests without widening scope.

## Alternatives considered

- **Start Scheduler inside FastAPI lifespan:** rejected because API restarts and multiple Uvicorn workers would couple background scheduling to HTTP process topology and risk duplicate schedulers.
- **Create an unmanaged background thread from API startup:** rejected for the same lifecycle ambiguity and poor shutdown/test control.
- **Introduce Celery/Redis or a separate scheduling service:** rejected because it violates the current local-first modular-monolith boundary and adds infrastructure before a demonstrated need.
- **Let APScheduler execute Agent callbacks directly:** rejected because it would collapse Schedule, Task, Dispatch, and Worker responsibilities and bypass the durable queue boundary.
