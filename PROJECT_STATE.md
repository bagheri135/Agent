# Project State

This file is the single authoritative record of the actual state of the Agent project. Every
future implementation milestone must update this file before it can be accepted for review.

- Last updated: 2026-12-20
- Updated during: Phase 0 finalization (work items 1 and 5 completed for review; Phase 0 not
  yet closed)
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
model calls. Local model providers such as Ollama are optional. Scope comes only from the
approved HTML roadmap, stored unmodified at `docs/roadmap/Agent_Roadmap.html`.

## 3. Repository Information

- URL: https://github.com/bagheri135/Agent
- Default branch: `main`
- Working branch: `feature/initial-bootstrap`
- Remote: `origin` -> https://github.com/bagheri135/Agent.git
- Python package name: `agent`, version `0.1.0`
- License file: `LICENSE` (Apache-2.0)
- Approved roadmap: `docs/roadmap/Agent_Roadmap.html` (version 1.0, 15 phases, 131 tasks;
  SHA-256 `2c6143e88a8ff648c94b058a5fe41685075c33abf66fd8e96e2c96be66f011c5`)

## 4. Current Project Status

- Phase 1 (Foundation) is implemented and passes local checks and CI, but it is **not
  formally closed** because PR #1 is still open, Draft, and unmerged.
- Phase 0 (product definition and architecture foundation): the user approved work items 2
  (domain boundaries), 3 (security and permission architecture), 4 (ADRs), and 6 (data
  retention, portability and recovery). Work items 1 (`PROJECT_STATE.md`) and 5 (phase
  acceptance criteria for all roadmap phases) are completed and await user review. Phase 0 is
  **not closed**.
- No application feature from the roadmap exists beyond the Phase 1 foundation.
- Phase 2 has not started and needs explicit user approval.

## 5. Current Approved Phase

- Active phase: **Phase 0 — تثبیت محصول و معماری** (documentation only; awaiting final
  review).
- Next phase in roadmap order: **Phase 2 — Core Architecture & Domain Model** (not started).
- Phase 1 runs on PR #1 and is not formally closed.

## 6. Phase-by-Phase Progress

All 15 phases from the approved roadmap, in roadmap order:

| Phase | Title (from roadmap) | Roadmap tasks | Status | Evidence / note |
| --- | --- | --- | --- | --- |
| Phase 0 | تثبیت محصول و معماری | 12 | In review (not closed) | 4 work items approved by user; items 1 and 5 updated in the finalization commit; roadmap shows 6/12 tasks checked |
| Phase 1 | Foundation — زیرساخت اولیه | 16 | Implemented; PR #1 open Draft; not closed | `src/agent/`, `tests/`, CI workflow; roadmap shows 13/16 tasks checked |
| Phase 2 | Core Architecture & Domain Model | 9 | Not started | Roadmap only: `p2-*` |
| Phase 3 | Database & Agent Registry | 8 | Not started | Roadmap only: `p3-*` |
| Phase 4 | Scheduler & Durable Task Queue | 8 | Not started | Roadmap only: `p4-*` |
| Phase 5 | Agent Runtime & Worker Engine | 8 | Not started | Roadmap only: `p5-*` |
| Phase 6 | Security & Tool System | 8 | Not started | Roadmap only: `p6-*` |
| Phase 7 | Management API | 7 | Not started | Roadmap only: `p7-*` |
| Phase 8 | Monitoring & Observability | 7 | Not started | Roadmap only: `p8-*` |
| Phase 9 | AI Model Integration | 7 | Not started | Roadmap only: `p9-*` |
| Phase 10 | Multi-Agent Orchestration | 8 | Not started | Roadmap only: `p10-*` |
| Phase 11 | Plugin Platform & SDK | 9 | Not started | Roadmap only: `p11-*` |
| Phase 12 | Dashboard & User Interface | 8 | Not started | Roadmap only: `p12-*` |
| Phase 13 | Reliability, Backup & Portability | 7 | Not started | Roadmap only: `p13-*` |
| Phase 14 | Release & Open-Source Ecosystem | 9 | Not started | Roadmap only: `p14-*` |

Total: 15 phases, 131 roadmap tasks. The roadmap checkbox states are maintained only by the
user. Verification requirements for every phase are in
`docs/architecture/phase-acceptance-criteria.md`.

### Phase 0 work item status

| # | Work item | User checklist status | Evidence |
| --- | --- | --- | --- |
| 1 | `PROJECT_STATE.md` in repository root, actual state recorded | Completed for review | This file |
| 2 | Domain boundaries | Approved | `docs/architecture/domain-model.md` |
| 3 | Security and permission architecture | Approved | `docs/architecture/security-model.md` |
| 4 | Architecture Decision Records | Approved | `docs/decisions/0002`-`0012` |
| 5 | Phase acceptance criteria for all roadmap phases | Completed for review | `docs/architecture/phase-acceptance-criteria.md` |
| 6 | Data retention, portability and recovery policy | Approved | `docs/architecture/data-retention-and-recovery.md` |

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
- Scope reference: `docs/roadmap/Agent_Roadmap.html` (unmodified).
- Architecture documents: overview, domain model, security model, phase acceptance criteria
  (all 15 phases), data retention and recovery, ADRs 0001-0012, and this file.

Documents are not runtime features. No roadmap capability beyond the Phase 1 foundation exists
in code.

## 8. Pending Capabilities

All roadmap items in Phases 2-14 are **planned** and have no code today:

- Phase 2: Core Architecture & Domain Model.
- Phase 3: Database & Agent Registry.
- Phase 4: Scheduler & Durable Task Queue.
- Phase 5: Agent Runtime & Worker Engine.
- Phase 6: Security & Tool System.
- Phase 7: Management API.
- Phase 8: Monitoring & Observability.
- Phase 9: AI Model Integration.
- Phase 10: Multi-Agent Orchestration.
- Phase 11: Plugin Platform & SDK.
- Phase 12: Dashboard & User Interface.
- Phase 13: Reliability, Backup & Portability.
- Phase 14: Release & Open-Source Ecosystem.

See `docs/architecture/phase-acceptance-criteria.md` for the task-level deliverables and
verification requirements of each phase.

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
  (`docs/architecture/domain-model.md`, ADR 0003). Detailed entity contracts and state
  machines are Phase 2 work.
- Security model: least privilege, default deny, explicit permissions, human approval for
  sensitive actions (`docs/architecture/security-model.md`, ADRs 0006, 0007).
- Storage: no database exists yet. SQLite with SQLAlchemy 2.x and Alembic is the planned first
  storage; PostgreSQL is the planned later option (Phase 3).
- Scheduling: APScheduler 3.11.x is a candidate only; not installed and not selected as final
  (Phase 4).
- Roadmap authority: strict adherence to the approved HTML roadmap (ADR 0011).
- Verification requirements: `docs/architecture/phase-acceptance-criteria.md`.

## 11. Domain Model Status

- Conceptual definitions exist for six core concepts: Agent, Task, Schedule, Execution,
  Worker, Plugin (`docs/architecture/domain-model.md`).
- No database models, tables, migrations, or domain code exist.
- Detailed entity contracts, events, and state machine design are assigned to Phase 2.
- Concrete persistence design is deferred to Phase 3.

## 12. Plugin System Status

- Status: planned; no code exists (Phase 6 and Phase 11 in the roadmap).
- Policy: plugin-first extensibility with versioned, stable extension contracts (ADRs 0004,
  0005).
- Isolation policy: arbitrary third-party plugin execution must stay disabled until
  enforceable OS-level isolation is implemented and tested (ADR 0007). Sandbox technology
  selection is deferred until a documented cross-platform assessment exists.
- No plugin manager, marketplace, manifest loader, or permission enforcement exists.

## 13. Security Status

- GitHub private vulnerability reporting: **disabled** (verified with `gh api` on 2026-12-20).
  No GitHub security settings were changed. Enabling it is roadmap task `p1-security-setting`
  and an owner action.
- `SECURITY.md` describes the disabled state and gives a safe public fallback that contains no
  vulnerability details.
- No authentication, authorization middleware, permission enforcement, sandboxing, or audit
  logging exists in code. Planned in Phases 6, 7, and 11.
- No secrets are stored in the repository. `.env` is ignored. `.env.example` contains only
  non-secret defaults.
- Security architecture is documented in `docs/architecture/security-model.md`.

## 14. Database and Migration Status

- Database: none. No SQLAlchemy models, no Alembic configuration, no migration files.
- Planned path: SQLite first through SQLAlchemy 2.x and Alembic, behind a repository layer,
  with configuration-driven PostgreSQL support later (Phase 3).
- Retention, backup, and recovery requirements are documented in
  `docs/architecture/data-retention-and-recovery.md`; implementation is planned in Phase 13.
  Nothing is implemented.

## 15. Test and CI Results

Local checks passed on 2026-12-20 at Phase 0 commit `d9d81f06d5a58698f094a22e243c312e5c8b2286`
(documentation-only changes, no code change):

| Check | Result |
| --- | --- |
| `uv sync --locked` | passed |
| `uv run ruff check .` | All checks passed |
| `uv run ruff format --check .` | 29 files already formatted |
| `uv run pytest` | 1 passed, 0 warnings |
| `uv build` | wheel and sdist built; `dist/` removed and not committed |

GitHub Actions (verified through `gh run list` on 2026-12-20):

| Commit | Workflow | Result | Run |
| --- | --- | --- | --- |
| `d9d81f0` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50593762932 |
| `964e118` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50589809121 |
| `ff59a8e` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50589491224 |
| `ffcf3e2` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50588601611 |

The Phase 0 finalization commit contains documentation and roadmap-reference changes only. A
file cannot contain its own commit SHA; that SHA and its CI run are recorded in PR #1 and must
be copied into this section at the next milestone update.

## 16. Git Branch and Commit Information

Verified on 2026-12-20 before the Phase 0 finalization edits:

- Working branch: `feature/initial-bootstrap`
- Local HEAD: `d9d81f06d5a58698f094a22e243c312e5c8b2286`
- Remote `origin/feature/initial-bootstrap`: `d9d81f06d5a58698f094a22e243c312e5c8b2286`
- `main`: `5adc2eb4f75e030cca07f348cfbb043ab4a6cc16` (unchanged)
- Working tree: clean, except untracked `docs/roadmap/Agent_Roadmap.html` (user-supplied
  approved roadmap, added unmodified in the finalization commit)

Recent history on the branch:

- `d9d81f0` Add Phase 0 architecture foundation and project state record
- `964e118` Align Phase 1 documentation with final CI and security state
- `ff59a8e` Harden Phase 1 CI, line endings, security policy, and test client
- `ffcf3e2` Bootstrap Phase 1 foundation for Agent platform
- `5adc2eb` Initialize Agent repository with project identity and Apache-2.0 license

The Phase 0 finalization commit advances local and remote branch heads; its SHA is recorded in
PR #1.

## 17. Open Pull Requests

- PR #1: https://github.com/bagheri135/Agent/pull/1
  - State: OPEN, Draft
  - Base: `main`; head: `feature/initial-bootstrap`
  - Head commit verified on 2026-12-20 before the finalization edits:
    `d9d81f06d5a58698f094a22e243c312e5c8b2286`
  - The finalization commit updates the PR head; status and head SHA are shown in PR #1.
  - Not merged; must not be merged without explicit approval.

## 18. Architecture Decision Records

All ADRs are in `docs/decisions/`. ADR 0001 is unchanged. ADRs 0002-0012 were added in Phase 0
and were approved by the user as Phase 0 work item 4.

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

- GitHub private vulnerability reporting is disabled. Enabling it is an owner action
  (`p1-security-setting`).
- PR #1 remains Draft and unmerged; Phase 0 and Phase 1 are both not formally closed.
- Phase 0 still needs explicit user approval. Roadmap checkboxes are updated only by the user.
- Acceptance criteria for Phases 2-14 are requirements that no test has verified yet; several
  numeric targets (timing tolerances, timeouts, guardrails, scalability metrics) are not set
  by the roadmap and must be recorded before the related tests are written.
- No third-party plugin code may run until OS-level isolation is implemented and tested
  (ADR 0007). This is a policy gate, not a technical control yet; there is no plugin system.
- No permission enforcement, authentication, or audit logging exists yet. Until it exists,
  the system boundary is the local machine and configuration must keep the API bound to
  `127.0.0.1`.
- The project has one test. Later phases must add automated coverage as listed in the phase
  acceptance criteria.
- The roadmap is a local HTML file; its checkbox state is stored in the user's browser, not in
  Git. Only the user changes it.

## 20. Deferred Ideas

Recorded only as deferred items; they are not approved scope and add no phases:

- Sandbox technology selection (Docker, WASM, OS-level mechanisms, or others) after a
  documented cross-platform technical assessment.
- Plugin signing and integrity verification mechanisms.
- Encrypted secret export format for cross-machine recovery.
- PostgreSQL migration tooling details.

## 21. Approved Next Step

- User review of the updated Phase 0 documents (work items 1 and 5) and PR #1, then the user
  decides whether to accept and close Phase 0 and whether to approve Phase 2. Phase 2 must not
  start until the user gives explicit approval.

## 22. Recovery and Portability Status

- Status: **planned only**. No backup, export, migration, or restore feature exists
  (planned in Phase 13).
- Requirements are documented in `docs/architecture/data-retention-and-recovery.md`.
- Target: complete restore on a new machine, including Windows-to-Ubuntu migration, without
  repeating completed configuration work.
- Our own project history is portable through Git: all docs, roadmap reference, architecture
  decisions, source, lock file, and this state record are tracked text files.

## Update Procedure for Future Milestones

At the end of every milestone:

1. Update the affected sections of this file.
2. Record architecture or implementation changes.
3. Record actual test and CI results and the commit they belong to.
4. Record commit SHAs and PR status.
5. Record remaining risks and known issues.
6. Set section 21 (Approved Next Step) to exactly one next approved step.
