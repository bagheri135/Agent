# Phase Acceptance Criteria

This document defines measurable acceptance gates for every phase in the approved Agent
roadmap.

## Source of scope

The sole source of scope is the approved HTML roadmap stored at
[`docs/roadmap/Agent_Roadmap.html`](../roadmap/Agent_Roadmap.html).

- Roadmap title: نقشه راه توسعه Agent, version 1.0.
- SHA-256 verified on 2026-12-21 after the approved `p1-merge` checkbox synchronization and
  the correction of the static status note:
  `a7d448b0e682e6b1e040545757f0f127c836781cada64ae78a644e73ebe2d2c6`.
- Structure: 15 phases (Phase 0 to Phase 14) and 131 tracked tasks.
- Checkbox states at verification: 28 checked (Phase 0: 12 of 12; Phase 1: 16 of 16;
  Phases 2-14: 0 checked). Phase 0 and Phase 1 are completed and closed; Phase 2 has not
  started.

The roadmap scope is unmodified: phases, tasks, labels, identifiers, descriptions, and
ordering are immutable. The roadmap browser persistence was corrected (storage version 2
with `sourceChecks`; legacy version 1 browser state is ignored and re-saved in version 2).
No checkbox attribute or task was added, removed, or changed. Checkbox synchronization process:

- The assistant reviews the evidence for each task.
- After explicit approval, Freebuff updates the approved checkbox in the single authoritative
  repository roadmap (`docs/roadmap/Agent_Roadmap.html`), then commits and pushes the updated
  file.
- The user observes the updated roadmap in the project workspace or repository. The user is
  not required to maintain a second local copy of the roadmap.
- No task, label, description, identifier, or scope change is permitted.

The roadmap stays the source of scope; this document only explains how each roadmap item is
verified. Nothing here adds, removes, renames, reorders, or expands a phase, task, or
capability.

### Responsibility of each document

| Document | Responsibility |
| --- | --- |
| `docs/roadmap/Agent_Roadmap.html` | Approved scope: phases, tasks, checkbox states. |
| `PROJECT_STATE.md` | Actual implementation status, verified facts, evidence. |
| `docs/decisions/` | Recorded architecture decisions (ADRs). |
| `docs/architecture/phase-acceptance-criteria.md` (this file) | Verification requirements for each phase. |

## Measurement rules and limits

- Task identifiers (`data-task` values, for example `p3-alembic`) come from the roadmap and
  are the traceable unit of scope.
- Some roadmap tasks use words without a numeric target, such as "define delay behavior",
  "limits", "budget", or "scalability metrics". The roadmap gives no number for them. Where
  this happens, the phase must first record the chosen concrete value or rule in an ADR or in
  `PROJECT_STATE.md`, and must then test or demonstrate that value. This document does not
  invent such values. Each phase section marks these places under **Measurement notes**.
- A test that only checks a mock of the new code does not replace an integration or manual
  check listed for the phase.

## Phase closure policy

A phase is not complete because implementation has finished. Closure requires all of these:

1. Required implementation is completed.
2. Required tests are written and executed successfully.
3. Security and architectural review is completed where applicable.
4. Documentation is updated and consistent with the code.
5. `PROJECT_STATE.md` is updated with verified facts, commit SHAs, and evidence.
6. Evidence is available for review (commits, CI runs, command outputs).
7. The user explicitly approves closure through the established workflow, and all roadmap
   tasks of the phase are checked through the approved synchronization process.

The user makes the final acceptance decision. Freebuff synchronizes only explicitly approved
checkboxes in the single authoritative repository roadmap; the user is not required to
maintain a second local copy. An agent or contributor never marks a phase closed.

## Common gates for every phase

These gates apply to every phase below. Each phase section states its own specific criteria
on top of them.

**Common required evidence**: the commit SHA(s) of the phase, the GitHub Actions run URL and
result for the head commit, the list of roadmap task IDs covered, test output, and a
`PROJECT_STATE.md` update.

**Common blocking conditions**: any failing check or CI run; any task, feature, phase, or
subphase not in the roadmap; a modified roadmap scope, structure, label, identifier,
description, or ordering; a checkbox state changed without explicit user approval; a claim
in docs or PR text that code or tests do not support; missing `PROJECT_STATE.md` update;
secrets or personal data committed; regression of an earlier phase's behavior or tests.

**Common closure conditions**: all seven closure policy items, all roadmap tasks of the phase
checked through the approved synchronization process, and no open blocking condition.

---

## Phase 0 — تثبیت محصول و معماری

- **Roadmap identifier:** Phase 0 (`data-phase="0"`).
- **Roadmap task count:** 12 (`p0-vision`, `p0-scope`, `p0-public`, `p0-modular`, `p0-plugin`,
  `p0-state-rule`, `p0-state-file`, `p0-domain`, `p0-security`, `p0-adr`, `p0-acceptance`,
  `p0-recovery`).
- **Roadmap output:** initial architecture document, ADRs, and `PROJECT_STATE.md`.

### 1. Intended outcome

Turn the product idea into clear, executable architecture contracts before core development:
project state record, domain boundaries, security model, architecture decisions, acceptance
criteria, and retention and recovery policy. No application features.

### 2. Required deliverables

The six Phase 0 work items from the user directive:

1. `PROJECT_STATE.md` with all 22 required sections.
2. `docs/architecture/domain-model.md` covering Agent, Task, Schedule, Execution, Worker,
   Plugin, with relationships and lifecycles.
3. `docs/architecture/security-model.md` with principles, permission categories, plugin
   security, and human approval classes.
4. New ADRs in `docs/decisions/` with sequential identifiers; existing ADRs preserved.
5. `docs/architecture/phase-acceptance-criteria.md` (this file).
6. `docs/architecture/data-retention-and-recovery.md`.

Supporting deliverables:

- Consistent links from `README.md` and `docs/architecture/overview.md`.
- Approved roadmap stored at `docs/roadmap/Agent_Roadmap.html` with unchanged scope and
  structure; only explicitly approved checkbox states are synchronized.

### 3. Measurable acceptance criteria

- All six work items have a document in the repository. Work items 2, 3, 4, 6 were approved
  by the user. Work item 5 is complete and approved for checklist synchronization. Work item
  1 was independently reviewed and approved for checklist synchronization; all 12 Phase 0
  roadmap checkboxes are checked. The independent architectural reviewer formally approved
  and closed Phase 0 on 2026-12-20.
- `PROJECT_STATE.md` lists all 15 roadmap phase identifiers and titles exactly as in the
  roadmap, and records Phase 0 as completed and closed.
- Domain boundaries are unambiguous and distinguish definitions, scheduled work, execution
  attempts, and runtime processes.
- Security model states that a separate process is not a secure sandbox and that third-party
  plugin execution stays disabled until OS-level isolation is implemented and tested.
- ADR identifiers are sequential starting after the existing ADR 0001, and ADR 0001 is not
  modified.
- This document covers all 15 roadmap phases (Phase 0 to Phase 14), in roadmap order, with
  the nine required fields per phase, and adds no phase or capability.
- Retention and recovery requirements cover all listed data categories, backup scope, and
  recovery on a new machine, including Windows-to-Ubuntu migration.
- Git changes in Phase 0 are documentation only; no application code, dependency, or workflow
  changes.
- No secrets or personal information are added.

### 4. Required automated tests

No new automated tests. Existing CI must still pass (lint, format check, existing pytest,
package build), because Markdown and HTML additions must not break repository checks.

### 5. Required manual verification

- Review every new and changed document for consistency and accuracy.
- Confirm `docs/roadmap/Agent_Roadmap.html` scope and structure are unmodified: SHA-256
  matches the value above, and the only changes against the originally uploaded copy are the
  approved checkbox attributes (`p0-domain`, `p0-security`, `p0-adr`, `p0-acceptance`,
  `p0-recovery`, `p0-state-file`, `p1-pr-head`, `p1-security-setting`).
- Confirm PR #1 stays OPEN and Draft and `main` is unchanged. (Clarification added
  2026-12-21: this was a Phase 0 requirement at the time Phase 0 was finalized on
  2026-12-20. It describes the Phase 0 state, not the current repository state; it is not a
  requirement to keep PR #1 unmerged. With the user's approval, PR #1 was later merged into
  `main` on 2026-12-21 as merge commit `666cf597fa31955a73ec1b3f0dcfea491fc2b274`.)

### 6. Required evidence

- Commit SHA of the Phase 0 documentation commit and the finalization commit.
- CI run URL and result for each commit.
- List of created and modified files.
- `git diff --stat` showing documentation files only.
- The roadmap SHA-256 before and after the work.

### 7. Conditions that block acceptance

- Any code, dependency, workflow, or runtime behavior change.
- Missing required document or missing required section.
- A roadmap phase invented, renamed, reordered, or modified.
- Contradiction between `PROJECT_STATE.md` and the repository or GitHub state.
- CI failure.

### 8. Conditions required to close the phase

All closure policy items, plus explicit user approval after reviewing PR #1. Phase 0 was
formally approved and closed by the independent architectural reviewer on 2026-12-20. All
six items were reviewed and approved for checklist synchronization; all 12 of 12 Phase 0
roadmap tasks are checked.

---

## Phase 1 — Foundation — زیرساخت اولیه

- **Roadmap identifier:** Phase 1 (`data-phase="1"`).
- **Roadmap task count:** 16, from `p1-public-repo` to `p1-merge`.
- **Roadmap output:** installable, testable, extensible base.
- **Current roadmap state:** 16 of 16 tasks checked; `p1-pr-head` verified and checked;
  `p1-security-setting` implemented, independently reviewed and approved, and checked;
  `p1-merge` completed on 2026-12-21 (PR #1 merged into `main` as merge commit
  `666cf597fa31955a73ec1b3f0dcfea491fc2b274`) and checked. Phase 1 is closed.

### 1. Intended outcome

A minimal, tested, publicly publishable Python baseline for Agent: FastAPI application,
configuration, health endpoint, tests, lint and format checks, CI, and open-source repository
documents.

### 2. Required deliverables

- Public repository, Apache License 2.0, Python 3.12 with uv and src layout (`p1-public-repo`,
  `p1-license`, `p1-python`).
- `pyproject.toml`, `.python-version`, `uv.lock`, `src/agent/` package, `tests/`
  (`p1-fastapi`, `p1-config`, `p1-tests`, `p1-ruff`).
- GitHub Actions CI with SHA-pinned actions, Python 3.12, and `uv build` (`p1-ci`, `p1-build`).
- `README.md`, `LICENSE`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`,
  `.gitattributes`, `.env.example`, `.gitignore` (`p1-docs`, `p1-line-endings`).
- Test client dependency fix (`p1-httpx2`) and accurate PR/README/SECURITY text
  (`p1-pr-desc`).
- Remote branch SHA checked against PR #1 head (`p1-pr-head`): verified equal and checked in
  the repository roadmap.
- GitHub private vulnerability reporting (`p1-security-setting`): enabled on 2026-12-20,
  verified as enabled, independently reviewed and approved, and checked in the repository
  roadmap.
- Final review and merge of PR #1 into `main` (`p1-merge`): completed on 2026-12-21 with the
  user's approval; PR #1 merged into `main` as merge commit
  `666cf597fa31955a73ec1b3f0dcfea491fc2b274`; checked in the repository roadmap.

### 3. Measurable acceptance criteria

- `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`,
  and `uv build` all pass on the branch head.
- `GET /health` returns status, service name, and version.
- Runtime dependencies match only what the implemented code uses.
- CI runs lint, format check, tests, and build on pull requests and passes.
- Only documentation and foundation files exist; no roadmap feature is implemented.
- Repository is public, licensed Apache-2.0, default branch `main`.
- No secrets are committed.
- Remote branch SHA equals PR #1 head commit SHA (`p1-pr-head`).
- `SECURITY.md` states the verified private vulnerability reporting setting
  (`p1-security-setting`).
- `p1-merge` is done only by the user's decision through the normal GitHub flow.

### 4. Required automated tests

- One or more tests covering `GET /health`, including status code and response body.
- CI executes all quality gates.

### 5. Required manual verification

- Start the server locally and query `/health` and `/openapi.json`.
- Confirm LF line endings for tracked files with `git ls-files --eol`.
- Confirm the built wheel has the console entry point and license metadata.
- Confirm GitHub private vulnerability reporting state is read accurately in `SECURITY.md`.
- Confirm remote branch SHA and PR #1 head match.

### 6. Required evidence

- Commit SHAs and CI run URLs for the branch.
- Local command outputs for all quality gates.
- PR #1 link, OPEN and Draft, with description matching the final state; after merge, the
  merge record. (Clarification added 2026-12-21: this was an evidence requirement at the
  time Phase 0 was finalized on 2026-12-20. It describes the evidence expected then, not the
  current repository state. With the user's approval, PR #1 was later merged into `main` on
  2026-12-21 as merge commit `666cf597fa31955a73ec1b3f0dcfea491fc2b274`.)

### 7. Conditions that block acceptance

- Any failing check or CI run.
- Missing license, security policy, or contributing documents.
- Boundary violation from the approved restrictions (for example database, scheduler,
  workers, Ollama).
- PR description describing features that do not exist.
- PR merged before approval.

### 8. Conditions required to close the phase

All closure policy items, all 16 roadmap tasks of Phase 1 exercised, and
`p1-security-setting` and `p1-merge` completed by the owner. PR #1 must be reviewed and
explicitly approved by the user, and merged only by the user's decision through the normal
GitHub flow. Merging PR #1 closes Phase 1 only; it does not approve Phase 2. Current status:
`p1-pr-head` verified and checked; `p1-security-setting` implemented (Private Vulnerability
Reporting enabled on 2026-12-20), independently reviewed and approved, and checked;
`p1-merge` completed on 2026-12-21 (PR #1 merged into `main` as merge commit
`666cf597fa31955a73ec1b3f0dcfea491fc2b274`; CI on `main` green) and checked. Phase 1 is
closed.

---

## Phase 2 — Core Architecture & Domain Model

- **Roadmap identifier:** Phase 2 (`data-phase="2"`).
- **Roadmap task count:** 9, from `p2-agent` to `p2-review`.
- **Roadmap output:** domain model and stable internal contracts.

### 1. Intended outcome

Fix the domain model before database and Registry implementation: entities, events, plugin
concepts, and a state machine with allowed transitions.

### 2. Required deliverables

- Definitions of `Agent` (identity, configuration, states) (`p2-agent`), `Task` (input, output,
  priority, repetition policy) (`p2-task`), `Execution` (result, log, error, timing)
  (`p2-execution`), `Worker` (capacity, health, lifecycle) (`p2-worker`).
- `Event`, messages, and inter-component communication (`p2-events`).
- `Plugin`, `Extension Point`, and `Permission` concepts (`p2-plugin-contract`).
- State machine and allowed transitions (`p2-lifecycle`).
- Documentation and ADR entries for the domain model and decisions (`p2-adr`).
- Architecture review and acceptance criteria confirmation (`p2-review`).

### 3. Measurable acceptance criteria

- Every entity has documented fields, states, invariants, and ownership, consistent with
  `docs/architecture/domain-model.md` and ADRs 0003, 0004, 0005.
- The state machine lists every state and every allowed transition; every undefined
  transition is explicitly rejected or documented as forbidden.
- New or changed architecture decisions are recorded in new ADRs with sequential identifiers.
- `p2-review` is recorded with the reviewer decision and date in `PROJECT_STATE.md`.

### 4. Required automated tests

- The roadmap lists no test task for this phase. If the phase adds executable code (for
  example state enums or transition validation), unit tests must cover allowed and forbidden
  transitions. If the phase is documentation only, existing CI must pass and this must be
  stated in the evidence.

### 5. Required manual verification

- Architecture review of the domain model against the roadmap task list.
- Check that the model stays conceptual and does not add runtime or database features.

### 6. Required evidence

- Commit SHA and CI result.
- Links to updated documents and ADRs.
- Review decision for `p2-review` in `PROJECT_STATE.md`.

### 7. Conditions that block acceptance

- A state or transition that is ambiguous or contradictory between documents.
- Domain features implemented beyond the roadmap tasks.
- Missing ADR for a decision that changes the model.

### 8. Conditions required to close the phase

Common closure conditions, including user review of the domain model and state machine.

### Measurement notes

The roadmap gives no fixed state names or transition table. The phase defines them and must
document them fully; verification checks completeness, not a specific naming.

---

## Phase 3 — Database & Agent Registry

- **Roadmap identifier:** Phase 3 (`data-phase="3"`).
- **Roadmap task count:** 8, from `p3-db-design` to `p3-postgres`.
- **Roadmap output:** durable, manageable Registry.

### 1. Intended outcome

Store and manage real agents with a data model that can move from SQLite to PostgreSQL:
schema, SQLAlchemy layer, Alembic migrations, Registry CRUD, per-agent configuration, agent
lifecycle, and PostgreSQL path documentation.

### 2. Required deliverables

- Database schema and relations (`p3-db-design`).
- SQLAlchemy layer and session management (`p3-sqlalchemy`).
- Alembic setup and versioned migrations (`p3-alembic`).
- Agent Registry with CRUD operations (`p3-registry`).
- Stored and validated per-agent configuration (`p3-config`).
- Agent lifecycle: enable, stop, disable, archive (`p3-lifecycle`).
- Integration tests for database, migration, and Registry (`p3-tests`).
- PostgreSQL compatibility test and path documentation (`p3-postgres`).

### 3. Measurable acceptance criteria

- Schema and relations match the Phase 2 domain model; migrations create the schema from an
  empty database and downgrade cleanly.
- CRUD and lifecycle operations enforce valid state transitions and reject invalid ones.
- Per-agent configuration is validated and stored independently per agent.
- Integration tests run against a real SQLite database file, not only mocks.
- Application code does not use SQLite-only SQL unless explicitly documented; PostgreSQL path
  documents setup steps and known differences.
- Local-first rule holds: no external database is required to run the default setup.

### 4. Required automated tests

- Integration tests for migration upgrade/downgrade, Registry CRUD, configuration validation,
  and each lifecycle transition including invalid ones (`p3-tests`).
- PostgreSQL compatibility check or documented test procedure (`p3-postgres`).

### 5. Required manual verification

- Run migrations on a fresh database and inspect the resulting tables.
- Check the documented PostgreSQL path steps for accuracy.

### 6. Required evidence

- Commit SHA and CI result; test output listing the integration tests.
- Migration files and schema documentation.
- PostgreSQL compatibility results or the documented procedure and its recorded result.

### 7. Conditions that block acceptance

- Table changes applied without a migration.
- Registry logic that bypasses the Phase 2 state rules.
- Data loss on migrate downgrade or upgrade.
- SQLite-only SQL that is undocumented and breaks the PostgreSQL path.

### 8. Conditions required to close the phase

Common closure conditions; all eight tasks verified with integration test evidence.

---

## Phase 4 — Scheduler & Durable Task Queue

- **Roadmap identifier:** Phase 4 (`data-phase="4"`).
- **Roadmap task count:** 8, from `p4-scheduler` to `p4-tests`.
- **Roadmap output:** Scheduler and durable queue.

### 1. Intended outcome

Reliable minute-level and varied schedules without losing tasks during shutdown or crash:
an independent Scheduler, a database-backed durable queue, interval/cron/one-shot schedules,
idempotency, concurrency control, and recovery.

### 2. Required deliverables

- Scheduler independent of the API request cycle (`p4-scheduler`).
- Dispatch layer and database-backed durable queue (`p4-dispatch`).
- Interval, Cron, and one-shot schedules (`p4-intervals`).
- Minute-level scheduling and defined delay behavior (`p4-minute`).
- Duplicate execution prevention and Idempotency design (`p4-idempotency`).
- Concurrency control, locking, and overlap prevention (`p4-concurrency`).
- Recovery of missed jobs after restart or crash (`p4-recovery`).
- Tests for scheduling, load, concurrency, and recovery (`p4-tests`).

### 3. Measurable acceptance criteria

- The Scheduler runs without any API request in progress; a scheduled job fires with the API
  not serving requests.
- Queue state survives process restart because it is stored in the database.
- Interval, Cron, and one-shot schedules each produce the expected task set within the
  documented timing tolerance.
- Duplicate triggers do not create duplicate executions under the documented idempotency rule.
- Concurrent workers do not run the same due job twice; the locking rule is documented.
- Jobs missed during shutdown or crash are recovered or marked per the documented rule.
- Forbidden overlap is rejected or delayed per the documented policy.

### 4. Required automated tests

- Scheduling tests for interval, cron, one-shot, and minute-level timing (`p4-tests`).
- Load and concurrency tests with multiple workers or simulated workers (`p4-tests`).
- Restart/crash recovery test: stop the process while jobs are pending, restart, and verify
  the documented recovery outcome (`p4-recovery`, `p4-tests`).

### 5. Required manual verification

- Run the Scheduler locally with short-interval jobs and observe real triggers.
- Inspect the queue table before and after a forced restart.

### 6. Required evidence

- Commit SHA and CI result.
- Test output for timing, load, concurrency, and recovery tests.
- Documented delay and miss-recovery rules recorded in `PROJECT_STATE.md` or an ADR.

### 7. Conditions that block acceptance

- A Scheduler tied to the API request loop.
- Jobs held only in memory with no durable record.
- Unbounded duplicate execution under the documented rules.
- Tests that use only mocks of the schedule clock without any real-time or controlled-clock
  verification of the persisted queue.

### 8. Conditions required to close the phase

Common closure conditions; all eight tasks verified with timing and recovery evidence.

### Measurement notes

The roadmap does not give timing tolerances, delay thresholds, or load numbers. The phase must
record its chosen tolerance and load target before writing the tests, and test those values.

---

## Phase 5 — Agent Runtime & Worker Engine

- **Roadmap identifier:** Phase 5 (`data-phase="5"`).
- **Roadmap task count:** 8, from `p5-runtime` to `p5-tests`.
- **Roadmap output:** reliable execution engine.

### 1. Intended outcome

Controlled task execution, stored results, and safe recovery after failure: Agent Runtime and
task execution contract, worker management, timeout/cancellation, retry and backoff,
persisted inputs/outputs, crash behavior, and graceful shutdown.

### 2. Required deliverables

- Agent Runtime and task execution contract (`p5-runtime`).
- Worker management, capacity, and process lifecycle (`p5-workers`).
- Timeout, cancellation, and maximum duration limits (`p5-timeout`).
- Retry policy, backoff, and error classification (`p5-retry`).
- Stored input, output, result, and run time for each task (`p5-results`).
- Worker recovery and crash behavior (`p5-crash`).
- Safe shutdown and queue draining (`p5-shutdown`).
- Runtime, failure, retry, and recovery tests (`p5-tests`).

### 3. Measurable acceptance criteria

- A task runs through the documented execution contract and persists input, output, result,
  error (if any), and timestamps.
- A task that exceeds its limit is cancelled and recorded with the timeout outcome.
- Errors are classified per the documented rules; retry policy and backoff match them,
  including the maximum attempt count.
- Worker capacity limits are enforced by tests.
- Shutdown drains in-flight work up to the documented drain limit; unfinished work returns to
  the queue or is marked per the documented rule.
- A killed worker's tasks are recovered or marked per the documented crash rule, without
  duplicate side effects beyond that rule.

### 4. Required automated tests

- Runtime execution and result persistence tests (`p5-tests`).
- Timeout and cancellation tests (`p5-timeout`, `p5-tests`).
- Retry/backoff and error classification tests (`p5-retry`, `p5-tests`).
- Crash and shutdown/drain recovery tests (`p5-crash`, `p5-shutdown`, `p5-tests`).

### 5. Required manual verification

- Run a local worker against a small set of tasks and inspect the stored histories.
- Force a worker termination and confirm the documented recovery behavior.

### 6. Required evidence

- Commit SHA and CI result.
- Test output for runtime, failure, retry, timeout, and recovery tests.
- Documented timeout, retry, and drain rules in `PROJECT_STATE.md` or an ADR.

### 7. Conditions that block acceptance

- Task results that exist only in memory.
- Retry without a maximum limit.
- Shutdown that loses in-flight tasks without recording the outcome.
- Race conditions found by the concurrency tests left unresolved.

### 8. Conditions required to close the phase

Common closure conditions; all eight tasks verified with failure and recovery evidence.

### Measurement notes

The roadmap sets no numeric timeout, retry, or backoff values. The phase must record its
chosen values (as configuration defaults) before writing tests, and test those values.

---

## Phase 6 — Security & Tool System

- **Roadmap identifier:** Phase 6 (`data-phase="6"`).
- **Roadmap task count:** 8, from `p6-tools` to `p6-audit`.
- **Roadmap output:** controlled and safe execution environment.

### 1. Intended outcome

Prevent unlimited access by agents and plugins to the system, files, network, and sensitive
information: Tool Registry, least-privilege permission model, secrets handling, file and
network limits, a real sandbox, human approval, and audit logging.

### 2. Required deliverables

- Tool Registry and allowed tool contract (`p6-tools`).
- Permission model based on least privilege (`p6-permissions`).
- Secure secrets management that prevents secrets in logs (`p6-secrets`).
- File access limited to allowed paths (`p6-filesystem`).
- Network access policy and allowed destinations (`p6-network`).
- Real sandbox design for untrusted code and plugins (`p6-sandbox`).
- Human approval for sensitive and high-risk operations (`p6-approval`).
- Audit log and security boundary tests (`p6-audit`).

### 3. Measurable acceptance criteria

- Every tool is registered with an explicit permission set; the default is deny.
- A tool call without a required permission fails and is recorded in the audit log.
- Secrets are stored outside tracked files and never appear in logs; a test checks log output
  for secret values.
- Filesystem access outside allowed paths fails.
- Network destinations outside the policy fail.
- High-risk operations require explicit human approval and are blocked without it.
- Audit records exist for permission decisions, approvals, and sensitive actions.
- Sandbox design states which OS-level isolation is used, per ADR 0007; untrusted third-party
  plugin execution stays disabled until that isolation is implemented and tested.

### 4. Required automated tests

- Security boundary tests: denied permission, denied path, denied network destination,
  missing approval, secret not in logs, audit record written (`p6-audit`, plus the related
  task IDs).
- Sandbox escape attempts appropriate to the chosen isolation, once implemented.

### 5. Required manual verification

- Review the permission matrix against `docs/architecture/security-model.md`.
- Confirm the sandbox design assessment is documented and matches ADR 0007.
- Confirm default configuration denies untrusted plugin execution.

### 6. Required evidence

- Commit SHA and CI result.
- Security boundary test output.
- Permission matrix and sandbox assessment document references.
- Audit log sample showing a denied action and an approved action.

### 7. Conditions that block acceptance

- Any tool or plugin able to act without a permission check.
- Secrets found in logs or tracked files.
- A separate process presented as a secure sandbox (see ADR 0007).
- Sandbox claimed as implemented without a tested escape-attempt check.

### 8. Conditions required to close the phase

Common closure conditions; security review completed and recorded in `PROJECT_STATE.md`; all
eight tasks verified with boundary tests.

### Measurement notes

Sandbox technology selection is deferred by ADR 0007 until a documented cross-platform
assessment exists. Acceptance checks that the selected technology, assessment, and tests are
recorded; it does not prescribe a technology.

---

## Phase 7 — Management API

- **Roadmap identifier:** Phase 7 (`data-phase="7"`).
- **Roadmap task count:** 7, from `p7-api-design` to `p7-tests`.
- **Roadmap output:** stable, documented API.

### 1. Intended outcome

A stable, versioned API to manage agents, tasks, tools, and execution state: API contract and
versioning policy, agent API, task API, execution API, authentication and authorization,
OpenAPI documentation, and contract tests.

### 2. Required deliverables

- API contract design and versioning policy (`p7-api-design`).
- Agent management and configuration API (`p7-agent-api`).
- Schedule, queue, and task control API (`p7-task-api`).
- Execution history, output, and status API (`p7-execution-api`).
- Authentication and authorization suited to the deployment model (`p7-auth`).
- OpenAPI documentation and usage examples (`p7-docs`).
- API contract, permission, and version compatibility tests (`p7-tests`).

### 3. Measurable acceptance criteria

- The versioning policy is documented and applied to every endpoint.
- Each API group covers the operations listed in its roadmap task and validates input.
- Unauthenticated or unauthorized requests are rejected with clear status codes.
- OpenAPI output matches the implemented endpoints, and examples work.
- The existing `GET /health` endpoint still works.
- Every endpoint has at least one success and one failure test.
- Default local configuration keeps the API on `127.0.0.1` unless the deployment model
  documents another binding.

### 4. Required automated tests

- Contract tests for agent, task, and execution endpoints (`p7-tests`).
- Permission tests for allowed and denied access (`p7-auth`, `p7-tests`).
- Version compatibility tests against the documented policy (`p7-tests`).

### 5. Required manual verification

- Open the generated OpenAPI docs and run the documented examples.
- Check that the local-only binding rule is stated in the docs.

### 6. Required evidence

- Commit SHA and CI result.
- Test output for contract, permission, and version tests.
- API versioning policy reference (ADR or architecture doc) and the generated OpenAPI link.

### 7. Conditions that block acceptance

- Endpoints that change behavior without following the versioning policy.
- Management endpoints without permission checks.
- OpenAPI documentation that does not match actual routes.
- Breaking the health endpoint.

### 8. Conditions required to close the phase

Common closure conditions; API documentation reviewed and all seven tasks verified.

### Measurement notes

The roadmap does not fix the URL version scheme or authentication technology. The phase
records these in an ADR before implementation; acceptance checks consistency with that ADR.

---

## Phase 8 — Monitoring & Observability

- **Roadmap identifier:** Phase 8 (`data-phase="8"`).
- **Roadmap task count:** 7, from `p8-logs` to `p8-tests`.
- **Roadmap output:** operational observability.

### 1. Intended outcome

Make system behavior visible and diagnose errors and bottlenecks quickly: structured logging
with correlation IDs, metrics, live status, failure reports, alerts, resource monitoring, and
non-leakage tests.

### 2. Required deliverables

- Structured logging and Correlation ID (`p8-logs`).
- Metrics for execution, queue, worker, and system health (`p8-metrics`).
- Live status of agents and executions (`p8-agent-status`).
- Reports for errors, retries, failures, and long-running executions (`p8-failures`).
- Alerting framework and Notification Event (`p8-alerts`).
- Monitoring of CPU, RAM, disk, and model resources (`p8-resource`).
- Tests for metric correctness, alerts, and non-exposure of sensitive information
  (`p8-tests`).

### 3. Measurable acceptance criteria

- Log records are structured and carry a correlation ID through a task's lifecycle.
- Each listed metric has an explicit definition, unit, and source, and tests show it changes
  with the corresponding activity.
- Live status reflects actual agent and execution state after a change.
- Long-running, failed, and retried executions produce the documented report or alert.
- Resource values are reported for CPU, RAM, and disk; model resource reporting is present or
  documented as unavailable when no model provider is configured.
- No secret or sensitive value appears in logs, metrics, alerts, or reports.

### 4. Required automated tests

- Metric correctness tests (`p8-tests`, `p8-metrics`).
- Alert trigger and non-trigger tests (`p8-tests`, `p8-alerts`).
- Sensitive-information non-exposure tests across logs, metrics, and reports (`p8-tests`).
- Correlation ID propagation test (`p8-logs`).

### 5. Required manual verification

- Run a small workload and view logs, metrics, and live status together.
- Confirm at least one alert path works end to end.

### 6. Required evidence

- Commit SHA and CI result.
- Test output for metrics, alerts, and non-exposure tests.
- List of metrics with definitions and a sample alert event.

### 7. Conditions that block acceptance

- Secrets found in logs, metrics, or alerts.
- Metrics without a definition or test.
- Alerts that cannot be triggered in a documented scenario.

### 8. Conditions required to close the phase

Common closure conditions; all seven tasks verified with observability evidence.

### Measurement notes

The roadmap gives no thresholds for alerts or long-running classification. The phase records
its chosen thresholds before tests, and tests them.

---

## Phase 9 — AI Model Integration

- **Roadmap identifier:** Phase 9 (`data-phase="9"`).
- **Roadmap task count:** 7, from `p9-provider-api` to `p9-tests`.
- **Roadmap output:** optional, replaceable AI layer.

### 1. Intended outcome

Add analysis and reasoning to agents without making the system depend on an LLM: a
vendor-neutral provider interface, local Ollama provider, per-agent model settings, context
management, fallback, cost control, and local/mock tests.

### 2. Required deliverables

- Vendor-neutral Model Provider Interface (`p9-provider-api`).
- Local Ollama provider (`p9-ollama`).
- Per-agent model selection and settings (`p9-models`).
- Context, memory, and input/output limits (`p9-context`).
- Model failure, timeout, and provider fallback handling (`p9-fallback`).
- Resource use and budget control for optional paid requests (`p9-cost`).
- Local tests, Mock Provider, and model compatibility tests (`p9-tests`).

### 3. Measurable acceptance criteria

- Core features (agents, scheduling, tasks, execution) work with no model provider
  configured; tests prove this.
- The provider interface contains no vendor-specific fields.
- Ollama works as a local provider when available; its absence produces a defined error, not
  a crash.
- Per-agent model settings are stored and validated.
- Input/output limits are enforced; exceeding them follows the documented rule.
- A failing or timed-out provider triggers the documented fallback behavior.
- Budget controls block or stop optional paid requests when the documented budget is reached.
- No paid API is required for any test or default setup.

### 4. Required automated tests

- Mock Provider tests covering success, failure, timeout, and fallback (`p9-tests`,
  `p9-fallback`).
- Context limit enforcement tests (`p9-context`).
- Budget control tests (`p9-cost`).
- Compatibility tests against locally available models where present, and documented skip
  when absent (`p9-tests`).

### 5. Required manual verification

- Run against a real local Ollama model when one is installed and record the result.
- Confirm all deterministic features work with Ollama stopped.

### 6. Required evidence

- Commit SHA and CI result.
- Test output, including mock provider tests and any real-model result.
- Provider interface reference and fallback/budget documentation.

### 7. Conditions that block acceptance

- Core features that fail without a model provider.
- Tests that require a paid API key or network access to a paid service.
- Vendor-specific logic in the core outside a provider implementation.

### 8. Conditions required to close the phase

Common closure conditions; all seven tasks verified, including the no-provider baseline.

### Measurement notes

The roadmap sets no context sizes, timeout values, or budget numbers. The phase records its
chosen defaults and limits before tests, and tests those values.

---

## Phase 10 — Multi-Agent Orchestration

- **Roadmap identifier:** Phase 10 (`data-phase="10"`).
- **Roadmap task count:** 8, from `p10-messaging` to `p10-tests`.
- **Roadmap output:** multi-agent coordination engine.

### 1. Intended outcome

Controlled collaboration between independent agents with limits on loops, cost, time, and
access level: messaging contract, task delegation, mission decomposition, groups and roles,
coordination, guardrails, audit of the decision chain, and failure tests.

### 2. Required deliverables

- Messaging contract and inter-agent communication (`p10-messaging`).
- Task delegation and result handoff (`p10-delegation`).
- Mission decomposition into trackable subtasks (`p10-planning`).
- Agent groups and specialized roles (`p10-groups`).
- Coordination, dependencies, and subtask execution order (`p10-coordination`).
- Limits on delegation depth, loops, time, and resource use (`p10-guardrails`).
- Decision chain and collaboration audit records (`p10-audit`).
- Multi-agent scenario and communication failure tests (`p10-tests`).

### 3. Measurable acceptance criteria

- Messages follow the documented contract and are stored or traced.
- Delegation records which agent received a task and the returned result.
- Subtasks follow documented dependencies and order.
- Exceeding any guardrail limit (depth, loop, time, resource) stops further work per the
  documented rule and records the reason; tests cover each limit.
- Each delegation and guardrail stop appears in the audit trail.
- Communication failure between agents produces a defined outcome, not an unhandled crash.

### 4. Required automated tests

- Multi-agent scenario tests: delegation, decomposition, ordering, roles (`p10-tests`).
- Guardrail tests for depth, loop, time, and resource limits (`p10-guardrails`, `p10-tests`).
- Communication failure and timeout tests (`p10-tests`).
- Audit trail verification (`p10-audit`).

### 5. Required manual verification

- Run a documented multi-agent scenario and inspect the decision chain audit.

### 6. Required evidence

- Commit SHA and CI result.
- Test output for scenarios, guardrails, and failure tests.
- Documented guardrail values and a sample audit trail.

### 7. Conditions that block acceptance

- Delegation without a depth or loop limit.
- Untraced delegation or decisions.
- Communication failure that loses tasks without a recorded outcome.
- Guardrail values not documented before tests.

### 8. Conditions required to close the phase

Common closure conditions; all eight tasks verified with scenario and failure evidence.

### Measurement notes

The roadmap sets no numeric depth, loop, time, or resource limits. The phase records its
chosen defaults and tests them.

---

## Phase 11 — Plugin Platform & SDK

- **Roadmap identifier:** Phase 11 (`data-phase="11"`).
- **Roadmap task count:** 9, from `p11-extension-api` to `p11-tests`.
- **Roadmap output:** extensible platform and public SDK.

### 1. Intended outcome

Extend Agent without changing the core, with stricter security boundaries than a typical
editor extension model: Extension API, manifest, Plugin Manager, Plugin Host, Permission
Broker, real sandbox for untrusted plugins, SDK and example, plugin types, and tests.

### 2. Required deliverables

- Extension API and official extension points (`p11-extension-api`).
- Plugin Manifest with identifier, version, and compatibility (`p11-manifest`).
- Plugin Manager with install/remove/update lifecycle (`p11-manager`).
- Plugin Host and the communication model with the Core (`p11-host`).
- Permission Broker and explicit consent for permissions (`p11-permissions`).
- Separate execution and real sandbox for untrusted plugins (`p11-isolation`).
- Published Plugin SDK, official example, and development tools (`p11-sdk`).
- Support for AI Provider, Tool, Connector, Trigger, and UI Extension (`p11-types`).
- Version compatibility, permission, failure, and update tests (`p11-tests`).

### 3. Measurable acceptance criteria

- Extension points and manifest fields match the recorded extension contract ADR (ADR 0005).
- Plugin Manager install, remove, update, and failure rollback follow the documented rules.
- A plugin receives only permissions granted by explicit consent; denied permissions fail.
- Untrusted plugins run under the OS-level isolation recorded per ADR 0007; until that
  isolation is implemented and tested, the platform blocks untrusted plugin execution.
- SDK and example build and run against the documented contract.
- Each listed extension type has at least one working example or test.
- Incompatible manifest versions are rejected or handled per the documented compatibility
  rule.

### 4. Required automated tests

- Compatibility tests across supported manifest/contract versions (`p11-tests`).
- Permission consent and denial tests (`p11-permissions`, `p11-tests`).
- Plugin failure and update tests, including failed update rollback (`p11-manager`,
  `p11-tests`).
- Sandbox boundary tests appropriate to the chosen isolation (`p11-isolation`).

### 5. Required manual verification

- Install, use, update, and remove the official example plugin in a fresh environment.
- Confirm consent prompts show requested permissions before granting.
- Confirm untrusted plugins stay blocked without tested isolation.

### 6. Required evidence

- Commit SHA and CI result.
- Test output for compatibility, permission, failure, update, and isolation tests.
- SDK and example links, compatibility policy, and sandbox assessment reference.

### 7. Conditions that block acceptance

- Any plugin able to exceed granted permissions.
- Untrusted plugin execution enabled without implemented and tested OS-level isolation
  (ADR 0007).
- Updates that can leave a broken plugin with no rollback path.
- Contract changes that break documented compatibility without a version rule.

### 8. Conditions required to close the phase

Common closure conditions; security review recorded; all nine tasks verified.

### Measurement notes

Contract format, version scheme, and sandbox technology are deferred by ADRs 0005 and 0007.
The phase records the selected choice in an ADR before implementation; acceptance checks that
the implementation and tests match it.

---

## Phase 12 — Dashboard & User Interface

- **Roadmap identifier:** Phase 12 (`data-phase="12"`).
- **Roadmap task count:** 8, from `p12-frontend` to `p12-accessibility`.
- **Roadmap output:** complete management panel.

### 1. Intended outcome

Manage all capabilities visually and perform operations through a user interface: an
independent frontend, dashboard, agent management, task/schedule/live execution views, logs
and reports, models/tools/settings, plugins and permissions, and responsive, accessible,
multilingual design.

### 2. Required deliverables

- Chosen and set up independent frontend (`p12-frontend`).
- Overview dashboard with key indicators (`p12-dashboard`).
- Agent list, create, edit, and control (`p12-agents`).
- Task, Schedule, and live Execution management (`p12-tasks`).
- Logs, history, errors, and reports (`p12-logs`).
- Models, tools, and settings management (`p12-models`).
- Installed plugins and their permissions (`p12-plugins`).
- Responsive, accessible, and multilingual design (`p12-accessibility`).

### 3. Measurable acceptance criteria

- Every UI feature uses the Management API; the UI does not bypass API permissions.
- Each screen listed in the roadmap tasks performs its stated operation end to end.
- Authentication and permission failures show clear messages.
- Responsive layout works at the documented breakpoints; accessibility checks pass for the
  chosen standard; at least the documented languages switch correctly.
- Secrets are never displayed in full in the UI.

### 4. Required automated tests

- The roadmap lists no automated UI test task. Automated checks for the chosen frontend stack
  (build, type check, component or API contract tests) plus existing backend CI must pass.
- If the chosen stack provides end-to-end test tooling, at least one flow per roadmap screen
  group is covered; this is recorded in `PROJECT_STATE.md`.

### 5. Required manual verification

- Click through every roadmap screen in a browser and record the result.
- Check responsive layout at the documented breakpoints.
- Run the documented accessibility check and record its result.
- Switch languages and check the main screens.

### 6. Required evidence

- Commit SHA and CI result.
- Frontend build and check output.
- Manual verification record per screen, with browser and viewport (or device emulation)
  notes.
- Accessibility check output.

### 7. Conditions that block acceptance

- A screen that cannot perform its roadmap operation.
- UI access to data or operations that the API denies.
- Secrets shown in the UI.
- Missing accessibility or responsive check record.

### 8. Conditions required to close the phase

Common closure conditions; manual verification record complete for all eight tasks.

### Measurement notes

The roadmap does not select a frontend framework, breakpoints, accessibility standard, or
language list. The phase records these choices before implementation; acceptance checks the
implementation against the recorded choices.

---

## Phase 13 — Reliability, Backup & Portability

- **Roadmap identifier:** Phase 13 (`data-phase="13"`).
- **Roadmap task count:** 7, from `p13-backup` to `p13-dr`.
- **Roadmap output:** transferable and recoverable system.

### 1. Intended outcome

Keep the full system state through failure, device change, OS migration, or upgrade: automatic
backup, tested restore with validation, portability across Windows, WSL, Ubuntu, and another
machine, data migration, safe upgrade and rollback, scalability tests, and disaster recovery
documentation.

### 2. Required deliverables

- Automatic backup of database, settings, and essential data (`p13-backup`).
- Tested restore and backup integrity validation (`p13-restore`).
- Full transfer between Windows, WSL, Ubuntu, and another machine (`p13-portability`).
- Data and settings migration across versions and databases (`p13-migration`).
- Safe upgrade and rollback without data loss (`p13-upgrade`).
- Stress tests, worker capacity, and scalability metrics (`p13-scale`).
- Disaster Recovery documentation and failure scenarios (`p13-dr`).

### 3. Measurable acceptance criteria

- Backup contains the categories listed in
  `docs/architecture/data-retention-and-recovery.md`, with a manifest and checksums.
- Restore from backup on a fresh environment passes the documented post-restore checks.
- A corrupted or incomplete backup is rejected by validation.
- Migration between SQLite and PostgreSQL and between documented versions works per the
  documented procedure.
- Upgrade and rollback tests keep all data intact.
- Stress and capacity tests report the documented scalability metrics and their results.
- Disaster recovery scenarios document steps for each listed failure type.
- A recovery on a new machine does not require repeating completed user configuration, as
  required by ADR 0010.

### 4. Required automated tests

- Backup and restore round-trip test, including integrity validation failure
  (`p13-backup`, `p13-restore`).
- Migration upgrade/rollback tests (`p13-migration`, `p13-upgrade`).
- Stress and worker capacity tests with recorded metrics (`p13-scale`).

### 5. Required manual verification

- Perform the documented Windows-to-Ubuntu recovery procedure and record the result.
- Review each disaster recovery scenario step against the actual system.

### 6. Required evidence

- Commit SHA and CI result.
- Test output for backup, restore, integrity failure, migration, rollback, and stress tests.
- Sample backup manifest with checksums.
- Cross-platform recovery record and DR documentation reference.

### 7. Conditions that block acceptance

- Restore that loses any backed-up category without a documented rule.
- Data loss after upgrade or rollback.
- Backup without integrity validation.
- Cross-platform recovery steps that were never executed and recorded.

### 8. Conditions required to close the phase

Common closure conditions; all seven tasks verified, including the recorded cross-platform
recovery.

### Measurement notes

The roadmap gives no numeric scalability targets or backup schedule interval. The phase
records these values before tests; acceptance checks the recorded values and results.

---

## Phase 14 — Release & Open-Source Ecosystem

- **Roadmap identifier:** Phase 14 (`data-phase="14"`).
- **Roadmap task count:** 9, from `p14-install` to `p14-v1`.
- **Roadmap output:** stable open-source product and plugin ecosystem.

### 1. Intended outcome

Prepare Agent for installation, use, development, and global community contribution: install
guides, complete documentation, examples, Plugin Marketplace, publishing and signing process,
releases, security and supply-chain review, community process, and the stable 1.0 release.

### 2. Required deliverables

- Install and run guide for Windows and Linux (`p14-install`).
- User, developer, API, and Plugin SDK documentation (`p14-docs`).
- Sample agents, templates, and tutorial projects (`p14-examples`).
- Plugin Marketplace and public plugin index (`p14-marketplace`).
- Publishing process, package signing, publisher review, and plugin version management
  (`p14-publishing`).
- Semantic Versioning, release notes, and release packages (`p14-release`).
- Dependency, license, vulnerability, and supply-chain review (`p14-security`).
- Contribution guide, Code of Conduct, and community maintenance process (`p14-community`).
- Final acceptance test and stable 1.0 release (`p14-v1`).

### 3. Measurable acceptance criteria

- A new user can follow the install guide on Windows and Linux from a clean environment and
  reach a working `/health` response; both runs are recorded.
- Documentation covers all four listed audiences with working examples.
- Each example runs against the released version.
- Marketplace lists plugins and enforces the documented publisher review and signing rules;
  untrusted plugin execution remains governed by ADR 0007.
- Release packages carry the documented SemVer version and release notes.
- Security review lists checked dependencies, licenses, and vulnerability results with a
  disposition for each finding.
- Community documents exist and match the repository's actual contribution process.
- The final acceptance test passes against the released 1.0 package.

### 4. Required automated tests

- Automated checks for documentation links and example builds where feasible.
- Final acceptance test suite for the release candidate covering all earlier phase gates
  (`p14-v1`).
- Supply-chain checks (dependency and license scan) recorded with results (`p14-security`).

### 5. Required manual verification

- Follow the install guide on both Windows and Linux and record both results.
- Review marketplace submission and signing steps.
- Confirm release notes match the released package contents.

### 6. Required evidence

- Commit SHA and release tag, CI result, and release package links.
- Install records for Windows and Linux, final acceptance test output, supply-chain review
  results, and marketplace/publishing documentation.

### 7. Conditions that block acceptance

- Release without passing final acceptance tests.
- Install guide that fails on a listed platform.
- Unresolved critical security or license finding without a recorded disposition.
- Marketplace lacking the documented signing or review step.
- Untrusted plugin execution enabled contrary to ADR 0007.

### 8. Conditions required to close the phase

Common closure conditions; the user approves the 1.0 release; all nine tasks verified with
release and acceptance evidence.

### Measurement notes

The roadmap does not define the content of the final acceptance test. The phase records its
scope and test list in `PROJECT_STATE.md` before running it; acceptance checks that the
recorded list covers all earlier phase gates.

---

## Roadmap coverage summary

| Phase | Title (from roadmap) | Roadmap tasks | Coverage in this document |
| --- | --- | --- | --- |
| 0 | تثبیت محصول و معماری | 12 | Yes |
| 1 | Foundation — زیرساخت اولیه | 16 | Yes |
| 2 | Core Architecture & Domain Model | 9 | Yes |
| 3 | Database & Agent Registry | 8 | Yes |
| 4 | Scheduler & Durable Task Queue | 8 | Yes |
| 5 | Agent Runtime & Worker Engine | 8 | Yes |
| 6 | Security & Tool System | 8 | Yes |
| 7 | Management API | 7 | Yes |
| 8 | Monitoring & Observability | 7 | Yes |
| 9 | AI Model Integration | 7 | Yes |
| 10 | Multi-Agent Orchestration | 8 | Yes |
| 11 | Plugin Platform & SDK | 9 | Yes |
| 12 | Dashboard & User Interface | 8 | Yes |
| 13 | Reliability, Backup & Portability | 7 | Yes |
| 14 | Release & Open-Source Ecosystem | 9 | Yes |

Total: 15 phases, 131 tasks. All phases present in the approved roadmap are covered, in
roadmap order. No phase or task is added.

## Related documents

- [Approved Roadmap](../roadmap/Agent_Roadmap.html)
- [PROJECT_STATE.md](../../PROJECT_STATE.md)
- [Architecture Overview](overview.md)
- [ADR 0011: Strict Adherence to the Approved Roadmap](../decisions/0011-roadmap-adherence.md)
- [ADR 0012: PROJECT_STATE.md as the Authoritative Project State Record](../decisions/0012-project-state-record.md)
