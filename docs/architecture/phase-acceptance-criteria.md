# Phase Acceptance Criteria

This document defines measurable acceptance gates for the phases in the approved Agent
roadmap.

## Source of scope and limitation

The sole source of scope is the user's approved HTML roadmap. That file is not stored in this
repository and was not available in the workspace during Phase 0 work.

Because of that, this document maps **only the phases that project records verify**:

- **Phase 0 — Product Definition and Architecture Foundation**: the current documentation
  milestone, defined by the user's Phase 0 directive.
- **Phase 1 — Project foundation**: the initial FastAPI baseline delivered in PR #1.

Phase identifiers and titles after Phase 1 are **not invented here**. They must be copied from
the approved HTML roadmap before acceptance criteria can be written for them. Acceptance
criteria below clarify how existing work is verified; they do not add phases or expand scope.

## Phase closure policy

A phase is not complete because implementation has finished. Closure requires all of these:

1. Required implementation is completed.
2. Required tests are written and executed successfully.
3. Security and architectural review is completed where applicable.
4. Documentation is updated and consistent with the code.
5. `PROJECT_STATE.md` is updated with verified facts, commit SHAs, and evidence.
6. Evidence is available for review (commits, CI runs, command outputs).
7. The user explicitly approves closure through the established workflow.

The user makes the final acceptance decision and marks roadmap checkboxes. An agent or
contributor never marks a phase closed.

## Phase 0 — Product Definition and Architecture Foundation

### Intended outcome

An authoritative, reviewable architectural foundation: project state record, domain
boundaries, security model, architecture decisions, acceptance criteria, and retention and
recovery policy. No application features.

### Required deliverables

- `PROJECT_STATE.md` with all 22 required sections.
- `docs/architecture/domain-model.md` covering Agent, Task, Schedule, Execution, Worker,
  Plugin, with relationships and lifecycles.
- `docs/architecture/security-model.md` with principles, permission categories, plugin
  security, and human approval classes.
- New ADRs in `docs/decisions/` with sequential identifiers; existing ADRs preserved.
- `docs/architecture/phase-acceptance-criteria.md` (this file).
- `docs/architecture/data-retention-and-recovery.md`.
- Consistent links from `README.md` and `docs/architecture/overview.md`.

### Acceptance criteria

- All six work items have a document in the repository.
- Domain boundaries are unambiguous and distinguish definitions, scheduled work, execution
  attempts, and runtime processes.
- Security model states that a separate process is not a secure sandbox and that third-party
  plugin execution stays disabled until OS-level isolation is implemented and tested.
- ADR identifiers are sequential starting after the existing ADR 0001, and ADR 0001 is not
  modified.
- Acceptance criteria do not add phases or capabilities.
- Retention and recovery requirements cover all listed data categories, backup scope, and
  recovery on a new machine, including Windows-to-Ubuntu migration.
- Git changes in Phase 0 are documentation only; no application code changes.
- No secrets or personal information are added.
- `PROJECT_STATE.md` records Phase 0 as in review, not complete.

### Required automated tests

No new automated tests. CI must still pass (lint, format check, existing pytest, package
build), because Markdown changes must not break the repository checks.

### Required manual verification

- Review every new and changed document for consistency and route/status accuracy.
- Confirm the HTML roadmap file was not modified (it is absent from this repository).
- Confirm PR #1 stays OPEN and Draft and `main` is unchanged.

### Evidence required for review

- Commit SHA of the Phase 0 documentation commit.
- CI run URL and result for that commit.
- List of created and modified files.
- Confirmation that `git diff --stat` contains only documentation files.

### Conditions that block acceptance

- Any code, dependency, workflow, or runtime behavior change.
- Missing required document or missing required section.
- Roadmap phase invented or roadmap modified.
- Contradiction between `PROJECT_STATE.md` and the repository or GitHub state.
- CI failure.

### Conditions required to close the phase

All closure policy items, plus explicit user approval after reviewing PR #1. Until then the
status stays "in review".

## Phase 1 — Project Foundation

### Intended outcome

A minimal, tested, publicly publishable Python baseline for Agent: FastAPI application,
configuration, health endpoint, tests, lint and format checks, CI, and open-source repository
documents.

### Required deliverables

- `pyproject.toml`, `.python-version`, `uv.lock`, `src/agent/` package, `tests/`.
- `GET /health` endpoint and its test.
- Ruff and Pytest configuration.
- GitHub Actions CI workflow with SHA-pinned actions and a package build step.
- `README.md`, `LICENSE` (Apache-2.0), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`,
  `.gitattributes`, `.env.example`, `.gitignore`.

### Acceptance criteria

- `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`,
  and `uv build` all pass on the branch head.
- `GET /health` returns status, service name, and version.
- Runtime dependencies match only what the implemented code uses.
- CI runs lint, format check, tests, and build on pull requests and passes.
- Only documentation and foundation files exist; no roadmap feature is implemented.
- Repository is public, licensed Apache-2.0, default branch `main`.
- No secrets are committed.

### Required automated tests

- One or more tests covering `GET /health`, including status code and response body.
- CI executes all quality gates.

### Required manual verification

- Start the server locally and query `/health` and `/openapi.json`.
- Confirm LF line endings for tracked files with `git ls-files --eol`.
- Confirm the built wheel has the console entry point and license metadata.
- Confirm GitHub private vulnerability reporting state is read accurately in `SECURITY.md`.

### Evidence required for review

- Commit SHAs and CI run URLs for the branch.
- Local command outputs for all quality gates.
- PR #1 link, OPEN and Draft, with description matching the final state.

### Conditions that block acceptance

- Any failing check or CI run.
- Missing license, security policy, or contributing documents.
- Boundary violation from the approved restrictions (for example database, scheduler,
  workers, Ollama).
- PR description describing features that do not exist.
- PR merged before approval.

### Conditions required to close the phase

All closure policy items. PR #1 must be reviewed and explicitly approved by the user, and
merged only by the user's decision through the normal GitHub flow. Merging PR #1 closes
Phase 1 only; it does not approve Phase 2.

## Phases after Phase 1

Not mapped yet. The approved HTML roadmap was not available in the repository or workspace
during this work. Do not add phase identifiers or titles from memory or assumption.

When the roadmap reference is provided, each existing phase must get the same structure:

1. Intended outcome (from the roadmap only).
2. Required deliverables.
3. Acceptance criteria.
4. Required automated tests.
5. Required manual verification.
6. Evidence required for review.
7. Conditions that block acceptance.
8. Conditions required to close the phase.

## Related documents

- [PROJECT_STATE.md](../../PROJECT_STATE.md)
- [Architecture Overview](overview.md)
- [ADR 0011: Strict Adherence to the Approved Roadmap](../decisions/0011-roadmap-adherence.md)
