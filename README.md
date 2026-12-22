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

> **Development status:** Phases 0–2 are complete and closed. Phase 3 is in progress: database schema design ([PR #18](https://github.com/bagheri135/Agent/pull/18)), SQLAlchemy session management ([PR #19](https://github.com/bagheri135/Agent/pull/19)), and Alembic migration infrastructure ([PR #20](https://github.com/bagheri135/Agent/pull/20)) are merged. Agent Registry persistence and CRUD are implemented and merged through [PR #21](https://github.com/bagheri135/Agent/pull/21). Per-Agent configuration retrieval, validation, and revisioned updates are proposed in [PR #22](https://github.com/bagheri135/Agent/pull/22) and await exact-head validation. The project is not yet at a feature-complete release stage. See [PROJECT_STATE.md](PROJECT_STATE.md) for the authoritative status.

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

These are design documents, not runtime features. Phase 0 was approved and closed on 2026-12-20. Phase 1 is closed: all 16 Phase 1 tasks are checked, and PR #1 was merged into `main` on 2026-12-21. Phase 2 is also complete and closed. Phase 3 is in progress; see [PROJECT_STATE.md](PROJECT_STATE.md) for accepted implementation details and current validation gates.

### Planned — not implemented yet

- Multiple independent agents; per-agent configuration retrieval, validation, and revisioned updates are proposed in PR #22 and await exact-head validation.
- Minute-level recurring schedules and a scheduler.
- Task queues, execution workers, and persistent task history.
- Agent lifecycle management and inter-agent communication.
- Centralized orchestration and event-driven execution.
- Tool registry and model provider abstraction.
- Optional local LLM integration through Ollama.
- Management API, dashboard, monitoring, logs, error handling, and recovery.
- Backup, migration, and environment recovery.
- Agent Registry persistence and CRUD are accepted and merged through PR #21.
- Agent configuration retrieval, validation, and revisioned updates are proposed in open PR #22; lifecycle operations and persistence for other domain entities remain planned.

The planned items above are not yet accepted as part of the main branch. See [the architecture overview](docs/architecture/overview.md) and [PROJECT_STATE.md](PROJECT_STATE.md) for implementation and review status.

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
- [Architecture overview](docs/architecture/overview.md): architecture and component status.
- [Domain model](docs/architecture/domain-model.md): domain boundaries.
- [Agent Registry](docs/architecture/agent-registry.md): Registry persistence scope and transaction guarantees.
- [Agent Configuration](docs/architecture/agent-configuration.md): configuration validation and revisioned update contract.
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
