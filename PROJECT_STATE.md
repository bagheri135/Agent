# Project State

This file is the single authoritative record of the actual state of the Agent project. Every
future implementation milestone must update this file before it can be accepted for review.

- Last updated: 2026-12-20
- Updated during: Phase 1 final pre-merge review (roadmap synchronization policy corrected to
  the single authoritative repository roadmap; technical review completed; Phase 0 closed;
  Phase 1 active at 15/16 with only `p1-merge` outstanding) plus the roadmap browser
  persistence correction (storage version 2 with `sourceChecks`; legacy v1 browser state
  ignored and re-saved as version 2) plus the v2 payload project identity validation
  (version 2 payloads must have `project === "Agent"`; v2-shaped payloads that fail
  validation are rejected instead of being treated as legacy data) plus the rebase of
  `feature/initial-bootstrap` onto latest `main` (README conflict resolved) and the full
  local validation re-run on the rebased tree
- Status source: direct inspection of the local repository, remote GitHub state, GitHub API
  security settings, and GitHub Actions runs on 2026-12-20.
- Verified baseline: branch head commit `f62c7ddd806d15a04dd03ae651e7adcce0684cc4`,
  CI run https://github.com/bagheri135/Agent/actions/runs/50686463102 (success).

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
approved HTML roadmap, stored at `docs/roadmap/Agent_Roadmap.html` with immutable scope;
only explicitly approved checkbox states are synchronized there.

## 3. Repository Information

- URL: https://github.com/bagheri135/Agent
- Default branch: `main`
- Working branch: `feature/initial-bootstrap`
- Remote: `origin` -> https://github.com/bagheri135/Agent.git
- Python package name: `agent`, version `0.1.0`
- License file: `LICENSE` (Apache-2.0)
- Approved roadmap: `docs/roadmap/Agent_Roadmap.html` (version 1.0, 15 phases, 131 tasks;
  SHA-256 `9a825bd060ea0f53361a2cdff3df1154088e6dee0037d4eef5988ddfb9146fdb`)
- Roadmap browser persistence correction: the roadmap HTML persistence now uses storage
  version 2 with `sourceChecks`; legacy version 1 browser state is ignored and re-saved in
  version 2. The version 2 payload validation requires the project identity
  (`project === "Agent"`) plus plain-object `checks` and `sourceChecks`; a v2-shaped
  payload that fails validation is rejected (not treated as legacy data), and backups
  from another project are rejected on import. Checkbox attributes and counts are
  unchanged.

## 4. Current Project Status

- Phase 0 (product definition and architecture foundation): **Completed and closed**. The
  independent architectural reviewer formally approved and closed Phase 0 on 2026-12-20; all
  12 of 12 Phase 0 roadmap tasks are checked.
- Phase 1 (Foundation) is the current active phase. Its roadmap shows 15 of 16 tasks checked.
  The code is implemented and passes local checks and CI, but Phase 1 is **not formally
  closed** because `p1-merge` is incomplete and PR #1 is still open, Draft, and unmerged.
- Phase 1 task status:
  - `p1-pr-head`: verified (local HEAD, remote branch HEAD, and PR #1 head all equal) and
    checked in the repository roadmap.
  - `p1-security-setting`: implemented, independently reviewed and approved on 2026-12-20,
    and checked in the repository roadmap in this mission. GitHub Private Vulnerability
    Reporting is enabled and was verified as enabled.
  - `p1-merge`: pending. The final pre-merge technical and documentation review is complete
    and PR #1 is technically ready to merge. PR #1 must not be merged until the reviewer
    authorizes the separate merge mission. The checkbox is **not marked**.
- No application feature from the roadmap exists beyond the Phase 1 foundation.
- Phase 2 has not started and needs explicit user approval.

## 5. Current Approved Phase

- Active phase: **Phase 1 — Foundation — زیرساخت اولیه** (implemented; PR #1 open Draft;
  only `p1-merge` outstanding; not closed).
- Closed phase: **Phase 0 — تثبیت محصول و معماری** (closed by the independent architectural
  reviewer on 2026-12-20).
- Next phase in roadmap order: **Phase 2 — Core Architecture & Domain Model** (not started;
  needs explicit user approval).

## 6. Phase-by-Phase Progress

All 15 phases from the approved roadmap, in roadmap order:

| Phase | Title (from roadmap) | Roadmap tasks | Status | Evidence / note |
| --- | --- | --- | --- | --- |
| Phase 0 | تثبیت محصول و معماری | 12 | Completed and closed | Approved and closed by the independent architectural reviewer on 2026-12-20; roadmap shows 12/12 tasks checked |
| Phase 1 | Foundation — زیرساخت اولیه | 16 | Active; implemented; PR #1 open Draft; not closed | `src/agent/`, `tests/`, CI workflow; roadmap shows 15/16 tasks checked; only `p1-merge` remains unchecked |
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

Total: 15 phases, 131 roadmap tasks; 27 tasks are checked in the repository roadmap (Phase 0:
12 of 12; Phase 1: 15 of 16; Phases 2-14: 0). Roadmap checkbox process: the assistant reviews
the evidence; after explicit approval, Freebuff updates the approved checkbox in the single
authoritative repository roadmap (`docs/roadmap/Agent_Roadmap.html`), then commits and pushes
the updated file. The user observes the updated roadmap in the project workspace or
repository and does not need to maintain a second local copy. No task, label, identifier,
description, order, or scope change is permitted. Verification requirements for every phase
are in `docs/architecture/phase-acceptance-criteria.md`.

### Phase 0 work item status

| # | Work item | Repository roadmap task | Status | Evidence |
| --- | --- | --- | --- | --- |
| 1 | `PROJECT_STATE.md` in repository root, actual state recorded | `p0-state-file` | Approved; Phase 0 closed | This file |
| 2 | Domain boundaries | `p0-domain` | Approved; Phase 0 closed | `docs/architecture/domain-model.md` |
| 3 | Security and permission architecture | `p0-security` | Approved; Phase 0 closed | `docs/architecture/security-model.md` |
| 4 | Architecture Decision Records | `p0-adr` | Approved; Phase 0 closed | `docs/decisions/0002`-`0012` |
| 5 | Phase acceptance criteria for all roadmap phases | `p0-acceptance` | Approved; Phase 0 closed | `docs/architecture/phase-acceptance-criteria.md` |
| 6 | Data retention, portability and recovery policy | `p0-recovery` | Approved; Phase 0 closed | `docs/architecture/data-retention-and-recovery.md` |

The checkbox states in the repository HTML were synchronized by Freebuff only for the
explicitly approved tasks (the six Phase 0 tasks, `p1-pr-head`, and `p1-security-setting`).
The repository roadmap is the single authoritative roadmap; the user observes the updated
states in the workspace or repository and does not maintain a second local copy.

## 7. Implemented Capabilities

- FastAPI application factory `agent.main:create_app()` and module-level `app`.
- Console entry point `agent = agent.main:run` (uvicorn with configured host and port).
- Configuration through Pydantic Settings: `AGENT_` prefix, optional `.env`, fields `app_name`,
  `environment`, `api_host`, `api_port`.
- Health endpoint `GET /health` returning `{"status": "ok", "service": "Agent", "version": "0.1.0"}`.
- One Pytest test for the health endpoint.
- Ruff lint and format configuration; package build with Hatchling through `uv build`.
- GitHub Actions CI: lint, format check, tests, package build.
- Repository documents: `README.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`,
  `LICENSE`, `.env.example`, `.gitattributes`.
- Scope reference: `docs/roadmap/Agent_Roadmap.html` (scope and structure unchanged; eight
  approved checkbox attributes synchronized: six Phase 0, `p1-pr-head`, and
  `p1-security-setting`).
- Architecture documents: overview, domain model, security model, phase acceptance criteria
  (all 15 phases), data retention and recovery, ADRs 0001-0012, and this file.
- GitHub Private Vulnerability Reporting enabled on the repository (GitHub setting, not
  application code).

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

- GitHub Private Vulnerability Reporting: **enabled**. Enabled on 2026-12-20 through the
  GitHub API (`PUT /repos/bagheri135/Agent/private-vulnerability-reporting`). Verified with a
  fresh read-only request (`GET /repos/bagheri135/Agent/private-vulnerability-reporting`) on
  2026-12-20T08:46:40Z, which returned `{"enabled": true}`.
  Roadmap task: `p1-security-setting`. Independently reviewed and approved on 2026-12-20;
  the repository roadmap checkbox is checked.
- No other repository security setting was changed. Current verified values on 2026-12-20:
  `secret_scanning` enabled, `secret_scanning_push_protection` enabled,
  `dependabot_security_updates` disabled, `secret_scanning_non_provider_patterns` disabled,
  `secret_scanning_validity_checks` disabled. Repository visibility: public.
- `SECURITY.md` describes the enabled private reporting channel and gives safe reporting
  guidance without personal email addresses or secrets.
- Remaining limitations: no authentication, authorization middleware, permission enforcement,
  sandboxing, or audit logging exists in code. Planned in Phases 6, 7, and 11.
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

Local checks passed on 2026-12-20 on the branch tree of commit
`f62c7ddd806d15a04dd03ae651e7adcce0684cc4` (the branch head when the validation ran,
after rebasing the branch onto latest `main` and resolving the README conflict; roadmap
HTML inline script now enforces the v2 payload project identity validation; documentation,
project state, and roadmap hash references updated; application code, tests, and roadmap
checkbox attributes unchanged). The three commits after `f62c7dd` (`9851abb`, `aeba571`,
`8cfcbb3`) change only `PROJECT_STATE.md`; they change no code, test, CI configuration,
or roadmap file:

| Check | Result |
| --- | --- |
| `uv sync --locked` | passed |
| `uv run ruff check .` | All checks passed |
| `uv run ruff format --check .` | 29 files already formatted |
| `uv run pytest` | 1 passed |
| `uv build` | wheel and sdist built; `dist/` removed and not committed |

Additional manual verification on 2026-12-20:

- Branch rebase: `feature/initial-bootstrap` was rebased onto latest `main`; the README
  conflict was resolved by keeping the feature branch final README; the tree after the
  rebase is identical to the pre-rebase feature branch head.
- Built wheel `agent-0.1.0-py3-none-any.whl` contains the console entry point
  `agent = agent.main:run`, `License-Expression: Apache-2.0`, and the bundled `LICENSE` file.
- Live server started with `uv run agent` on `127.0.0.1:8123` (port 8000 was already used by
  another local application): `GET /health` returned HTTP 200 with
  `{"status":"ok","service":"Agent","version":"0.1.0"}` and `GET /openapi.json` returned
  HTTP 200 with title `Agent`, version `0.1.0`, and path `/health`.
- All tracked files use LF line endings (`git ls-files --eol`: 38 files `i/lf w/lf`).
- Roadmap v2 persistence implementation: storage version 2 with `sourceChecks`; v2 payload validation requires version 2, project `Agent`, plain-object `checks` and `sourceChecks`; v2-shaped payloads that fail validation are rejected (not treated as legacy data).
- Project identity validation: added to `isValidV2Payload()` in the roadmap HTML inline script; backups from another project are rejected on import with a Persian status message.
- Scenario results (jsdom harness; not real-browser testing; the jsdom harness is external to the repository and is not independently re-runnable in this repository): A legacy v1 migration, B local v2 override, C source change precedence, D new task default, E export/import round trip, F stale backup reconciliation, G reset to HTML defaults, H storage unavailable, I reject backup from another project; all pass.
- Storage failure tests: getItem throws, setItem throws, removeItem throws; all pass (storage unavailable path, setItem failure status with box still usable, v2 state stored despite removeItem failure).
- Verification method: jsdom harness (node + jsdom); no real browser test was performed.
- Remaining risk: jsdom harness is not a real browser; real-browser behavior of the inline script (events, file import and export) was not exercised in a real browser.
- New roadmap SHA-256: 9a825bd060ea0f53361a2cdff3df1154088e6dee0037d4eef5988ddfb9146fdb

GitHub Actions (verified through `gh run list` on 2026-12-20):

| Commit | Workflow | Result | Run |
| --- | --- | --- | --- |
| `8cfcbb3` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50707823810 |
| `f62c7dd` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50686463102 |
| `af1d1f2` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50644761700 |
| `820b144` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50677875373 |
| `95087f9` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50678668298 |
| `d467b77` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50605638088 |
| `ef0af21` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50604477191 |
| `d209fa1` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50601960786 |
| `215adb9` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50598478470 |
| `e4c2bb8` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50596950015 |
| `d9d81f0` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50593762932 |
| `964e118` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50589809121 |
| `ff59a8e` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50589491224 |
| `ffcf3e2` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50588601611 |

The last fully verified baseline is `8cfcbb3`, the current branch head, which is also the
latest completed CI run listed here. The local validation commands were run on the tree of
`f62c7dd`; the commits after it (`9851abb`, `aeba571`, `8cfcbb3`) change only
`PROJECT_STATE.md`, so the validated code, tests, CI configuration, and roadmap file are
unchanged. The commit that updates this file contains only documentation corrections; a
file cannot contain its own commit SHA, so that SHA and its CI run are recorded in PR #1
and in the final report, and must be copied into this section at the next milestone update.

## 16. Git Branch and Commit Information

Verified with Git and GitHub CLI on 2026-12-20; the branch was rebased onto latest `main`,
the full validation was re-run on the rebased tree, and the project state was synchronized
with the results; these SHAs show the current branch head:

- Working branch: `feature/initial-bootstrap`
- Local HEAD: `8cfcbb3f91c2bd1ea47c9bb7ef5b4074e4a24583` (current branch head)
- Remote `origin/feature/initial-bootstrap`: `8cfcbb3f91c2bd1ea47c9bb7ef5b4074e4a24583`
- PR #1 head commit: `8cfcbb3f91c2bd1ea47c9bb7ef5b4074e4a24583` (matches local and remote)
- `main`: `80907f82a68fde6d77c11002a99ec02ac677c624`
- Working tree: clean
- Branch commit count: 19 commits in total; 17 ahead of `main`, 0 behind.

Recent history on the branch (newest first, 19 commits):

- `8cfcbb3` Simplify pytest result row
- `aeba571` Correct pytest result row in project state
- `9851abb` Synchronize project state with post-rebase validation results
- `f62c7dd` Record latest baseline and CI result in project state
- `4974ad3` Update project state with latest baseline and CI results
- `617923d` Correct roadmap v2 payload project identity validation and update project state
- `bb49e97` Correct roadmap browser persistence with storage version 2
- `0368ff7` Correct roadmap synchronization policy and finalize pre-merge project state
- `4c55654` Synchronize approved p1-security-setting checkbox and update Phase 1 records
- `f60f6eb` Finalize Phase 1 verification, enable private reporting, and sync p1-pr-head
- `68fbcdd` Synchronize approved p0-state-file checkbox and finalize Phase 0 state
- `e90a28b` Synchronize approved Phase 0 roadmap checkboxes and reconcile project state
- `33ee177` Finalize Phase 0 state and phase acceptance criteria
- `9170bfe` Add Phase 0 architecture foundation and project state record
- `b797940` Align Phase 1 documentation with final CI and security state
- `f35bb8c` Harden Phase 1 CI, line endings, security policy, and test client
- `45e84ce` Bootstrap Phase 1 foundation for Agent platform
- `80907f8` docs(agent): write project overview and development status
- `5adc2eb` Initialize Agent repository with project identity and Apache-2.0 license

Special case for this file: `PROJECT_STATE.md` cannot contain the SHA of the commit that
updates it. The next commit (this update of the document) advances the branch head above;
its SHA is available in PR #1 and in the final report. The baseline recorded in this
section is the current branch head at the time of writing; the commit SHA of this update is
recorded in PR #1 and in the final report. No earlier SHA in this section is presented as
the current latest SHA after that commit is pushed.

## 17. Open Pull Requests

- PR #1: https://github.com/bagheri135/Agent/pull/1
  - Verified with `gh pr view 1` on 2026-12-20: OPEN, Draft, base `main`, head
    `feature/initial-bootstrap`, mergeable clean, not merged.
  - Head commit: `8cfcbb3f91c2bd1ea47c9bb7ef5b4074e4a24583`
    (equal to local and remote branch head).
  - CI run on that head commit: https://github.com/bagheri135/Agent/actions/runs/50707823810 (success).
  - The rebase, the full validation re-run, and the project state synchronization are
    recorded in this section; the actual SHA and CI result of the commit that updates this
    document are shown in PR #1 and in the final report.
  - Draft status is not changed; PR #1 must stay OPEN and Draft and must not be merged
    without explicit approval.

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

- PR #1 remains Draft and unmerged; Phase 1 is not formally closed.
- `p1-security-setting` is implemented, independently approved, and checked in the
  repository roadmap.
- `p1-merge` remains open and is an owner action after independent review. The final
  technical review found no blocking code or CI defects; merge authorization is pending.
- Phase 0 is closed. Phase 2 must not start until the user gives explicit approval.
- Repository security settings other than Private Vulnerability Reporting are unchanged;
  Dependabot security updates, non-provider secret scanning patterns, and secret scanning
  validity checks remain disabled. These are not part of approved scope in this mission.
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
- The roadmap is an HTML file. The repository file `docs/roadmap/Agent_Roadmap.html` is the
  single authoritative roadmap; approved checkbox states are updated there, committed, and
  pushed through the documented process, and no second local copy is required. The roadmap
  page script can load older tick states from browser storage in a browser that opened it
  before; the checked attributes in the repository file remain authoritative. Scope, labels,
  identifiers, descriptions, and ordering stay immutable.

## 20. Deferred Ideas

Recorded only as deferred items; they are not approved scope and add no phases:

- Sandbox technology selection (Docker, WASM, OS-level mechanisms, or others) after a
  documented cross-platform technical assessment.
- Plugin signing and integrity verification mechanisms.
- Encrypted secret export format for cross-machine recovery.
- PostgreSQL migration tooling details.

## 21. Approved Next Step

- Independent reviewer inspection of this pre-merge review commit. After approval, the
  reviewer may authorize a separate mission to merge PR #1 (`p1-merge`) through the normal
  GitHub flow and mark that checkbox; the reviewer then decides Phase 1 closure. Do not mark
  `p1-merge`, do not merge PR #1, and do not start Phase 2 until the user gives explicit
  approval.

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
