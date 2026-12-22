# ADR 0001: Initial Architecture

- Status: Accepted
- Date: 2026-12-20

## Context

Agent is a new, independent, public open-source project. It must be local-first and extensible,
and it must not depend on paid AI API services. Phase 1 needs a clean, tested foundation, not a
full feature set.

## Decision

1. **Language and tooling**: Python 3.12, managed with uv. Build backend is Hatchling.
2. **Web framework**: FastAPI, with Pydantic and Pydantic Settings for models and configuration.
3. **Architecture style**: Modular monolith. One application process with clear internal module
   boundaries. Components are added as packages under `src/agent/`.
4. **Layout**: `src` layout, with the package at `src/agent/` and tests in `tests/`.
5. **Configuration**: Environment variables with the `AGENT_` prefix, plus an optional `.env`
   file. `.env.example` documents the variables.
6. **Storage**: Not implemented in Phase 1. SQLite with SQLAlchemy 2.x and Alembic is the
   planned first database. PostgreSQL is the planned scaling option, selected by
   configuration through the same repository layer.
7. **Scheduling**: APScheduler 3.11.x is the current candidate for the scheduler. It is not
   installed in Phase 1 because no scheduled work exists yet.
8. **Model providers**: Optional. Ollama is the planned first local provider, accessed through
   a Model Provider Interface. Deterministic jobs must not require model calls.
9. **Dependencies**: Only the dependencies needed by currently implemented code are declared.
   SQLAlchemy, Alembic, APScheduler, and Ollama are deferred until a feature uses them.
10. **Quality gates**: Ruff for lint and format, Pytest for tests, and a GitHub Actions CI
    workflow that runs lint, format check, and tests on every pull request.
11. **License**: Apache License 2.0, unmodified official text in `LICENSE`.

## Consequences

- The application starts quickly and has few dependencies.
- No database or distributed infrastructure exists yet. Each planned component needs its own
  design and ADR before implementation.
- Adding the first database requires adding SQLAlchemy and Alembic, and adding the repository
  layer.
- Microservices, Redis, Celery, Docker, and Kubernetes are intentionally excluded. They add
  operational cost without a current need.
- The module boundaries allow later extraction of components if a real need appears.
