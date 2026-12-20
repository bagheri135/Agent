# Project State

This file is the single authoritative record of the actual state of the Agent project. Every
future implementation milestone must update this file before it can be accepted for review.

- Last updated: 2026-12-20
- Updated during: Phase 0 documentation work (prepared for review; Phase 0 not yet closed)
- Status source: direct inspection of the local repository, remote GitHub state, and GitHub
  Actions runs on 2026-12-20.

Status labels used in this file:

- **Implemented**: exists in the code and is verified by tests or direct checks.
- **Partially implemented**: a limited part exists; the rest is planned.
- **Planned**: in the approved scope; no code exists.
- **Unverified**: claimed or expected, but not checked.
- **Deferred**: not in current scope; recorded as a future idea.

## 1. Project Identity

- Name: Agent
- Description: An independent, local-first, extensible Agent Management Platform.
- License: Apache License 2.0 (unmodified official text in `LICENSE`; GitHub detects
  `apache-2.0`).
- Repository visibility: public.
- Owner: `bagheri135`.

## 2. Project Vision

Agent runs on the user's own machine, manages multiple independent agents, and executes
scheduled work without mandatory paid AI services. Deterministic routine jobs must not need
model calls. Local model providers such as Ollama are optional. The full vision and scope
come only from the user's approved HTML roadmap, which is not stored in this repository.

## 3. Repository Information

- URL: https://github.com/bagheri135/Agent
- Default branch: `main`
- Working branch: `feature/initial-bootstrap`
- Remote: `origin` -> `https://github.com/bagheri135/Agent.git`
- Python package name: `agent`, version `0.1.0`
- License file: `LICENSE` (Apache-2.0)

## 4. Current Project Status

- Phase 1 (project foundation) is implemented and passes local checks and CI, but it is **not
  formally closed** because PR #1 is still open and unmerged.
- Phase 0 (product definition and architecture foundation) documents are prepared on
  `feature/initial-bootstrap` and await human review. Phase 0 is **not marked complete**.
- No application feature from the planned roadmap exists beyond the Phase 1 foundation.
- Phase 2 has not started.

## 5. Current Approved Phase

- Active phase: **Phase 0 — Product Definition and Architecture Foundation** (documentation
  only; awaiting review).
- Phase 1 work is complete in code and CI, pending formal closure of PR #1.

## 6. Phase-by-Phase Progress

| Phase | Title | Status | Evidence |
| --- | --- | --- | --- |
| Phase 0 | Product Definition and Architecture Foundation | In review (not closed) | Architecture docs, ADRs 0002-0012, this file |
| Phase 1 | Project foundation (initial FastAPI baseline) | Implemented; PR #1 open Draft; not closed | `src/agent/`, `tests/`, CI workflow, commit `964e118` |
| Later phases | Not recorded here | Not started | Approved HTML roadmap not available in this repository; see `docs/architecture/phase-acceptance-criteria.md` |

Phase identifiers and titles beyond Phase 1 are not invented in this file. They must be copied
from the approved HTML roadmap when that reference is provided.

## 7. Implemented Capabilities

- FastAPI application factory `agent.main:create_app()` and module-level `app`.
- Console entry point `agent = agent.main:run` (uvicorn with configured host and port).
- Configuration through Pydantic Settings: `AGENT_` prefix, optional `.env`, fields `app_name`,
  `environment`, `api_host`, `api_port`.
- Health endpoint `GET /health` returning `{"status":"ok","service":"Agent","version":"0.1.0"}`.
- One Pytest test for the health endpoint.
- Ruff lint and format configuration; package build with Hatchling through `uv build`.
- GitHub Actions CI: lint, format check, tests, package build.
- Repository documents: `README.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`,
  `LICENSE`, `.env.example`, `.gitattributes`.
- Architecture documents: overview, domain model, security model, phase acceptance criteria,
  data retention and recovery, ADRs 0001-0012, and this file.

## 8. Pending Capabilities

All of these are **planned** and have no code today:

- Agent Registry, Agent Runtime, lifecycle management.
- Scheduler for minute-level recurring schedules.
- Task Queue and Execution Workers.
- Orchestrator and Event System.
- Tool Registry and Model Provider Interface (Ollama optional).
- Inter-Agent Messaging.
- Persistent storage (SQLite first, PostgreSQL later).
- Management API endpoints other than `/health`.
- Dashboard, monitoring, observability, backup and recovery features.
- Plugin system, plugin manifests, plugin isolation, permission enforcement.

## 9. Technology Stack

- Language: Python 3.12 (`.python-version`).
- Tooling: uv 0.13.6 for environment and lock file; Hatchling build backend; `src` layout.
- Runtime dependencies (`pyproject.toml`, `uv.lock`): fastapi, pydantic, pydantic-settings,
  uvicorn.
- Development dependencies: pytest, ruff, httpx2 (test client transport for Starlette
  `TestClient`; dev-only).
- Deferred, not installed: SQLAlchemy, Alembic, APScheduler, Ollama client libraries.
- CI: GitHub Actions with SHA-pinned `actions/checkout` v7.0.1 and `astral-sh/setup-uv`
  v10.4.2, `contents: read` permission.

## 10. Architecture Overview

- Style: modular monolith (ADR 0001, ADR 0002). One Python application with explicit internal
  module boundaries under `src/agent/`.
- Current modules: `agent.main` (factory and entry point), `agent.api` (HTTP routes),
  `agent.core` (configuration).
- Conceptual domain: Agent, Task, Schedule, Execution, Worker, Plugin
  (`docs/architecture/domain-model.md`, ADR 0003).
- Security model: least privilege, default deny, explicit permissions, human approval for
  sensitive actions (`docs/architecture/security-model.md`, ADRs 0006, 0007).
- Storage: no database exists yet. SQLite with SQLAlchemy 2.x and Alembic is the planned first
  storage; PostgreSQL is the planned later option.
- Scheduling: APScheduler 3.11.x is a candidate only; not installed and not selected as final.
- Roadmap authority: strict adherence to the approved HTML roadmap (ADR 0011).

## 11. Domain Model Status

- Conceptual definitions exist for six core concepts: Agent, Task, Schedule, Execution,
  Worker, Plugin (`docs/architecture/domain-model.md`).
- No database models, tables, migrations, or domain code exist.
- Concrete data model and persistence design are deferred to the phase that implements
  persistence.

## 12. Plugin System Status

- Status: planned; no code exists.
- Policy: plugin-first extensibility with versioned, stable extension contracts (ADRs 0004,
  0005).
- Isolation policy: arbitrary third-party plugin execution must stay disabled until
  enforceable OS-level isolation is implemented and tested (ADR 0007). Sandbox technology
  selection is deferred until a documented cross-platform assessment exists.
- No plugin manager, marketplace, manifest loader, or permission enforcement exists.

## 13. Security Status

- GitHub private vulnerability reporting: **disabled** (verified with `gh api` on 2026-12-20).
  No GitHub security settings were changed.
- `SECURITY.md` describes the disabled state and gives a safe public fallback that contains no
  vulnerability details.
- No authentication, authorization middleware, permission enforcement, sandboxing, or audit
  logging exists in code.
- No secrets are stored in the repository. `.env` is ignored. `.env.example` contains only
  non-secret defaults.
- Security architecture is documented in `docs/architecture/security-model.md`.

## 14. Database and Migration Status

- Database: none. No SQLAlchemy models, no Alembic configuration, no migration files.
- Planned path: SQLite first through SQLAlchemy 2.x and Alembic, behind a repository layer,
  with configuration-driven PostgreSQL support later.
- Retention, backup, and recovery requirements are documented in
  `docs/architecture/data-retention-and-recovery.md`; nothing is implemented.

## 15. Test and CI Results

Local checks run on 2026-12-20 with the working tree based on commit `964e118` (Phase 1
docs-only correction commit `964e11881ba9c07ce505686c5a47157c13d602ac`):

| Check | Result |
| --- | --- |
| `uv sync --locked` | passed |
| `uv run ruff check .` | All checks passed |
| `uv run ruff format --check .` | 13 files already formatted |
| `uv run pytest` | 1 passed, 0 warnings |
| `uv build` | wheel and sdist built; `dist/` removed and not committed |

GitHub Actions (verified through `gh run list` on 2026-12-20):

| Commit | Workflow | Result | Run |
| --- | --- | --- | --- |
| `964e118` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50589809121 |
| `ff59a8e` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50589491224 |
| `ffcf3e2` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50588601611 |

Phase 0 adds Markdown files only. The Phase 0 commit SHA is recorded in PR #1 and must be
copied here at the next milestone update (a file cannot contain its own commit SHA).

## 16. Git Branch and Commit Information

Verified on 2026-12-20 before Phase 0 edits:

- Working branch: `feature/initial-bootstrap`
- Local HEAD: `964e11881ba9c07ce505686c5a47157c13d602ac`
- Remote `origin/feature/initial-bootstrap`: `964e11881ba9c07ce505686c5a47157c13d602ac`
- `main`: `5adc2eb4f75e030cca07f348cfbb043ab4a6cc16`
- Working tree: clean

Recent history on the branch:

- `964e118` Align Phase 1 documentation with final CI and security state
- `ff59a8e` Harden Phase 1 CI, line endings, security policy, and test client
- `ffcf3e2` Bootstrap Phase 1 foundation for Agent platform
- `5adc2eb` Initialize Agent repository with project identity and Apache-2.0 license

## 17. Open Pull Requests

- PR #1: https://github.com/bagheri135/Agent/pull/1
  - State: OPEN, Draft
  - Base: `main`; head: `feature/initial-bootstrap`
  - Head commit verified on 2026-12-20: `964e11881ba9c07ce505686c5a47157c13d602ac`
  - Mergeable: yes
  - Not merged; must not be merged without explicit approval.

## 18. Architecture Decision Records

All ADRs are in `docs/decisions/`. ADR 0001 is unchanged. ADRs 0002-0012 were added in Phase 0.

| ADR | Title | Status |
| --- | --- | --- |
| 0001 | Initial Architecture | Accepted |
| 0002 | Modular Monolith as Initial Architecture | Accepted |
| 0003 | Explicit Separation of Agent, Task, Schedule, Execution, and Worker | Accepted |
| 0004 | Plugin-First Extensibility Architecture | Accepted |
| 0005 | Versioned, Stable Extension Contracts | Accepted (contract format deferred) |
| 0006 | Least-Privilege Security | Accepted (enforcement deferred) |
| 0007 | Isolation of Untrusted Plugins | Accepted (sandbox technology deferred) |
| 0008 | Persistent Execution History | Accepted (storage design deferred) |
| 0009 | Local-First Operation | Accepted |
| 0010 | Portability and Complete Environment Recovery | Accepted (format and tooling deferred) |
| 0011 | Strict Adherence to the Approved Roadmap | Accepted |
| 0012 | PROJECT_STATE.md as the Authoritative Project State Record | Accepted |

Deferred technical selections: sandbox technology, extension contract format and version
scheme, exact storage schema, scheduler library final choice, backup archive format.

## 19. Known Issues and Risks

- The approved HTML roadmap is not stored in this repository or workspace. Phase acceptance
  criteria cover only Phase 0 and Phase 1 until the roadmap reference is supplied.
- GitHub private vulnerability reporting is disabled. Enabling it is an owner action.
- PR #1 remains Draft and unmerged; Phase 1 is not formally closed.
- The Phase 0 documentation commit SHA is not yet recorded in this file (see section 15).
- No third-party plugin code may run until OS-level isolation is implemented and tested
  (ADR 0007). This is a policy gate, not a technical control yet; there is no plugin system.
- No permission enforcement, authentication, or audit logging exists yet. Until it exists,
  the system boundary is the local machine and configuration must keep the API bound to
  `127.0.0.1`.
- The project has one test. Later phases need broader automated coverage.

## 20. Deferred Ideas

Recorded only as deferred items; they are not approved scope and add no phases:

- Sandbox technology selection (Docker, WASM, OS-level mechanisms, or others) after a
  documented cross-platform technical assessment.
- Plugin signing and integrity verification mechanisms.
- Encrypted secret export format for cross-machine recovery.
- PostgreSQL migration tooling details.

## 21. Approved Next Step

- Human review of the Phase 0 documents on PR #1 and review of the Phase 1 foundation.
- The user decides whether to accept and close Phase 0 and whether to approve the next phase.
- Phase 2 must not start until the user gives explicit approval.

## 22. Recovery and Portability Status

- Status: **planned only**. No backup, export, migration, or restore feature exists.
- Requirements are documented in `docs/architecture/data-retention-and-recovery.md`.
- Target: complete restore on a new machine, including Windows-to-Ubuntu migration, without
  repeating completed configuration work.
- Our own project history is already portable through Git: all docs, architecture decisions,
  source, lock file, and this state record are tracked text files in the repository.

## Update Procedure for Future Milestones

At the end of every milestone:

1. Update the affected sections of this file.
2. Record architecture or implementation changes.
3. Record actual test and CI results and the commit they belong to.
4. Record commit SHAs and PR status.
5. Record remaining risks and known issues.
6. Set section 21 (Approved Next Step) to exactly one next approved step.
