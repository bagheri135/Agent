# Architecture Overview

This document describes the intended architecture of Agent and the current status of each
component.

## Goals

- Local-first: run on a single machine without cloud services.
- Extensible: add agents, tools, and model providers without changing the core.
- Reliable: keep deterministic scheduled work independent of language models.
- Recoverable: persist enough state to restore the environment after a failure.
- Optional AI: local model providers such as Ollama are optional, never mandatory.

## Status values

- **Implemented**: the component exists in the code and does work.
- **Designed**: the component's architecture and boundaries are documented and accepted, but runtime code may not exist yet.
- **Planned**: the component is part of the design, but its detailed architecture or implementation is not yet complete.
- **Not yet designed**: the component is required, but its design is still open.

## Component status

| Component | Status | Notes |
| --- | --- | --- |
| Agent Registry | Planned | Stores agent definitions, configuration, and responsibilities. |
| Agent Runtime | Planned | Loads an agent and runs its tasks in an isolated context. |
| Scheduler | Designed (Phase 4) | Dedicated long-lived process remains pending; persistent Schedule definitions and deterministic Interval/Cron/One-shot trigger calculations are implemented. Runtime dispatch remains pending. |
| Task Queue | Implemented (dispatch admission) | Database-backed Task persistence, validated queue admission, priority/FIFO ordering, and durable queue sequence; Worker acquisition and retries remain pending. |
| Execution Workers | Planned | Take tasks from the queue and run them. |
| Orchestrator | Planned | Coordinates agents, tasks, and lifecycle events. |
| Model Provider Interface | Planned | Abstracts model providers. Ollama is an optional provider. |
| Tool Registry | Planned | Registers tools that agents can call. |
| Event System | Planned | Publishes and delivers internal events. |
| Inter-Agent Messaging | Planned | Lets agents exchange messages through a controlled channel. |
| Persistent Storage | Planned | Stores agents, tasks, history, and events. SQLite first, PostgreSQL later. |
| Monitoring and Observability | Planned | Logs, metrics, and run history. |
| Management API | Implemented (partial) | Only `GET /health` exists. All management endpoints are planned. |
| Dashboard | Not yet designed | Web UI for management and monitoring. |
| Backup and Recovery | Planned | Requirements defined in [data-retention-and-recovery.md](data-retention-and-recovery.md); no code yet. |

## Modular monolith

Agent is developed as one Python codebase with clear internal modules. Each component listed
above will be a module (or package) inside `src/agent/`, with explicit interfaces between
modules. The codebase may expose multiple supervised process entry points when a component
has an independent lifecycle; the Management API and the Scheduler are separate processes,
not separate microservices.

This approach is preferred over microservices for these reasons:

1. **Simpler operations.** One repository, one dependency environment, and a small number of
   explicitly supervised local processes.
2. **Simpler development.** One repository, one test suite, and shared application configuration.
3. **No network boundary between internal components.** Components use application interfaces
   directly, so there is no need for service discovery, message brokers, or distributed tracing
   at the start.
4. **Easier refactoring.** Module boundaries can change quickly while the design is still new.
5. **Local-first fit.** A single-machine platform does not need independently deployed services
   for each component.

A component can become an independently deployed service later only if a measured need appears.
Module boundaries make that change possible without a rewrite.

## Storage: SQLite first, PostgreSQL later

- Phase 1 uses no database at all.
- The first persistence work will use SQLite, accessed through SQLAlchemy 2.x and managed with
  Alembic migrations.
- Database access will go through a repository layer inside the application.
- The application will not rely on SQLite-only SQL features.
- PostgreSQL 16 compatibility for the current Registry, migrations, configuration, and lifecycle path is exercised in CI; SQLite remains the default local-first backend.
- Because SQLAlchemy and Alembic support both databases, the same models and migrations can
  target PostgreSQL later.
- PostgreSQL is the planned database for larger deployments or for multiple concurrent worker
  processes. The choice will be configuration-driven, not a code change.

## Optional local model providers

- Routine deterministic jobs run as plain Python code and never call a model.
- Model access goes through the Model Provider Interface.
- Ollama is the planned first local provider. Other providers can be added later.
- No paid API service is a required dependency.
- If no model provider is configured, all non-model features must still work.

## Application layers today

```text
src/agent/
  main.py        Application factory (create_app) and run() entry point
  api/           HTTP layer (FastAPI routers)
  core/          Shared configuration (Pydantic Settings)
```

New components are added as new packages under `src/agent/` when their design is accepted.

## Related documents

- [Approved Roadmap](../roadmap/Agent_Roadmap.html): source of project scope.
- [PROJECT_STATE.md](../../PROJECT_STATE.md): authoritative current project state.
- [ADR 0001: Initial architecture](../decisions/0001-initial-architecture.md)
- [Domain Model](domain-model.md)
- [Security and Permissions Model](security-model.md)
- [Phase Acceptance Criteria](phase-acceptance-criteria.md)
- [Phase 3 Integration Tests](phase3-integration-tests.md)
- [PostgreSQL Compatibility and Test Path](postgresql.md)
- [Scheduler Architecture](scheduler.md)
- [Durable Dispatch and Task Queue](dispatch.md)
- [Data Retention and Recovery](data-retention-and-recovery.md)
- [Architecture Decision Records](../decisions/)
