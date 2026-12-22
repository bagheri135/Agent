# Agent

<p align="center">
  <strong>An independent, local-first, extensible Agent Management Platform.</strong>
  <br />
  Build and manage autonomous agents on your own machine, with scheduled execution designed around reliable, model-independent workflows.
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12" /></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-foundation-009688?logo=fastapi&logoColor=white" alt="FastAPI foundation" /></a>
  <a href="https://docs.astral.sh/uv/"><img src="https://img.shields.io/badge/Package%20manager-uv-DE5FE9" alt="uv package manager" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-blue.svg" alt="Apache License 2.0" /></a>
  <img src="https://img.shields.io/badge/Development-Pre--Alpha-orange" alt="Pre-Alpha development status" />
</p>

Agent is designed to run on your own machine, manage multiple independent agents, and execute scheduled work without mandatory paid AI services. Deterministic, routine jobs will not require model calls. Local model providers such as Ollama will remain optional.

> **Development status:** Phase 0 (product definition and architecture) and Phase 1 (the initial application foundation) are complete and closed. Phase 1 was merged into `main` through [PR #1](https://github.com/bagheri135/Agent/pull/1) on 2026-12-21. Phase 2 (Core Architecture & Domain Model) is complete and closed; Phase 3 (Database Persistence) is in progress. The project is not yet at a feature-complete release stage. See [PROJECT_STATE.md](PROJECT_STATE.md) for the authoritative status.

## Project principles

- **Local-first:** core operation is designed for a user's own machine; cloud services are not mandatory.
- **Model-independent execution:** deterministic routine work should run without an LLM call.
- **Optional AI:** local model providers such as Ollama are intended to be optional integrations.
- **Modular monolith:** begin with one application and explicit internal boundaries instead of premature distributed services.
- **Extensibility with safeguards:** future tools and plugins must follow stable contracts and enforceable isolation policies.
- **Recoverability:** data retention, backup, portability, and recovery are architectural requirements.

These principles describe the approved direction of the project; they should not be read as a claim that all corresponding runtime capabilities already exist.

## Implementation status

Agent is in an early stage. This section separates what exists today from what is planned.

### Implemented — Phase 1 foundation

- FastAPI application factory (`agent.main:create_app`) and runnable entry point (`agent`).
- Environment-based configuration with Pydantic Settings (`AGENT_*` variables, optional `.env`).
- Health-check endpoint: `GET /health`.
- Pytest test suite covering the health check.
- Ruff lint and format configuration.
- GitHub Actions CI workflow: Ruff lint, Ruff format check, Pytest, and package build with `uv build`.

### Architecture documentation — Phase 0, completed and closed

- [`PROJECT_STATE.md`](PROJECT_STATE.md): authoritative record of the actual project state.
- [Approved roadmap](docs/roadmap/Agent_Roadmap.html): the source of project scope.
- [`docs/architecture/`](docs/architecture/): overview, domain model, security model, phase acceptance criteria for all 15 roadmap phases, and data retention and recovery requirements.
- [`docs/decisions/`](docs/decisions/): architecture decision records (ADRs).

These are design documents, not runtime features. Phase 0 was approved and closed on 2026-12-20. Phase 1 is closed: all 16 Phase 1 tasks are checked, and PR #1 was merged into `main` on 2026-12-21. Phase 2 (Core Architecture & Domain Model) is complete and closed; Phase 3 (Database Persistence) is in progress.

### Implemented — Phase 3 database infrastructure (domain schema still proposed)

- SQLAlchemy Engine and transaction-scoped Session infrastructure (`p3-sqlalchemy`).
- Alembic versioned migration configuration and initial empty baseline revision (`p3-alembic`, validation pending).
- The proposed domain schema is not yet implemented as ORM tables; see [database schema design](docs/architecture/database-schema.md) and [Alembic migration workflow](docs/architecture/alembic-migrations.md).

### Planned — not implemented yet

- Multiple independent agents and per-agent configuration.
- Minute-level recurring schedules and a scheduler.
- Task queues, execution workers, and persistent task history.
- Agent lifecycle management and inter-agent communication.
- Centralized orchestration and event-driven execution.
- Tool registry and model provider abstraction.
- Optional local LLM integration through Ollama.
- Management API, dashboard, monitoring, logs, error handling, and recovery.
- Database backup and environment recovery; versioned migration tooling is implemented, but domain schema migrations remain future work.
- SQLite persistence with a path to PostgreSQL.

The remaining planned capabilities above are not implemented yet; the database migration tooling is the exception noted in the implemented section. See [the architecture overview](docs/architecture/overview.md) for details.

## Requirements

- Python 3.12
- [uv](https://docs.astral.sh/uv/) for dependency and environment management

## Installation

```bash
git clone https://github.com/bagheri135/Agent.git
cd Agent
uv sync --locked
```

Copy the example environment file if you want to change local settings:

```bash
cp .env.example .env
```

## Running locally

```bash
uv run agent
```

Or run the ASGI app directly:

```bash
uv run uvicorn agent.main:app --host 127.0.0.1 --port 8000
```

The server listens on `http://127.0.0.1:8000` by default.

Check the health endpoint:

```bash
curl http://127.0.0.1:8000/health
```

Expected response:

```json
{"status": "ok", "service": "Agent", "version": "0.1.0"}
```

## Development setup

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv build
```

Apply formatting fixes with `uv run ruff format .`.

## Testing

```bash
uv run pytest
```

Tests live in `tests/` and use Pytest with FastAPI's `TestClient`, which runs on `httpx2`.
`httpx2` is a development-only dependency and is not part of the runtime package.

## Configuration

Settings are read from environment variables with the `AGENT_` prefix, or from a local `.env`
file. See [`.env.example`](.env.example) for the available variables. Never commit `.env` files or secrets.

## Documentation

- [Approved roadmap](docs/roadmap/Agent_Roadmap.html): approved roadmap and single authoritative source of scope; approved checkbox states are recorded in this repository file.
- [`PROJECT_STATE.md`](PROJECT_STATE.md): authoritative current project state.
- [Alembic migration workflow](docs/architecture/alembic-migrations.md): versioned database migrations and baseline commands.
- [Architecture overview](docs/architecture/overview.md): architecture and component status.
- [Domain model](docs/architecture/domain-model.md): domain boundaries.
- [Security and permissions model](docs/architecture/security-model.md): security and permissions.
- [Phase acceptance criteria](docs/architecture/phase-acceptance-criteria.md): phase acceptance gates.
- [Data retention and recovery](docs/architecture/data-retention-and-recovery.md): retention, backup, and recovery requirements.
- [Architecture Decision Records](docs/decisions/): recorded architecture decisions.

## Project structure

```text
.github/workflows/ci.yml     GitHub Actions CI workflow
PROJECT_STATE.md             Authoritative project state record
docs/architecture/           Architecture documents
docs/decisions/              Architecture decision records
docs/roadmap/                Approved HTML roadmap (source of scope)
src/agent/                   Application package
  main.py                    Application factory and entry point
  api/                       HTTP layer
  core/                      Shared configuration
tests/                       Automated tests
```

## Contributing

Contributions are welcome. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) before you open a pull
request. All participants must follow the [Code of Conduct](CODE_OF_CONDUCT.md).

For security issues, follow [`SECURITY.md`](SECURITY.md) instead of opening a public issue.

## License

Apache License 2.0. See [`LICENSE`](LICENSE).
