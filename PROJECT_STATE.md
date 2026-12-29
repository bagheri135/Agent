# Project State

This file is the single authoritative record of the actual state of the Agent project. Every
future implementation milestone must update this file before it can be accepted for review.

## Current authoritative snapshot — 2026-12-28

- Repository: `bagheri135/Agent`; default branch: `main`.
- PR #42 implementation squash-merge: `962bf12afbc6dbadcb4aad441597a3ac8d52ce35`; official Roadmap synchronization commit: `060a219c56775331160ec9ff264b39c522160cba`.
- `p6-permissions` was accepted and squash-merged through PR #43. Validated PR head: `3d25d986cd0092d7915186eb0c4368088cfabd95`; merge commit: `afc7444ceacf33e7bc57ddf2de55d95e32b10655`. Exact-SHA validation passed (200 passed, 1 skipped); GitHub Actions CI run `51866167241` succeeded. Roadmap synchronization commit: `10d83d8a20c25f9b8d1fa9f9ec9637b964be905b`.
- `p6-secrets` was accepted and squash-merged through PR #44. Validated PR head: `89c2b1a1d247039d32f4093ef1697f6f89947db7`; merge commit: `b257084d4ac7145b31b7d0aa66c9c7f4bee94d65`. Exact-SHA validation passed (272 passed, 1 skipped); GitHub Actions CI run `51876740656` succeeded on that exact head. Local Windows Credential Locker integration test passed; native Linux Secret Service test was skipped because no daemon was available in CI. Official Roadmap synchronization commit: `c2496bef9385e673a31fbab654941e807971635e`. `p6-filesystem` and `p6-network` are now accepted and closed.
- `p6-sandbox` was implemented, validated and squash-merged through PR #47. Validated PR head: `85f793d91b022fc1599f815f61087e8d79144465`; merge commit: `930d021`. Exact-head validation passed (Windows: sandbox 203 passed / 46 skipped, full suite 876 passed / 70 skipped; Linux Docker with bubblewrap 0.12.0 as non-root uid 1000: sandbox 247 passed / 2 skipped, full suite 940 passed / 6 skipped); GitHub Actions CI run `51962888048` succeeded on that exact head.
- `p6-approval` was implemented, validated and squash-merged through PR #48. Validated PR head: `537618b99e9470218f003069b0a8d64120345377`; merge commit: `d474021`. Exact-head validation passed (Windows: full suite 929 passed / 70 skipped; Linux Docker: full suite 993 passed / 6 skipped); GitHub Actions CI run `51966815928` succeeded on that exact head.
- `p6-audit` (branch `feature/p6-audit`, base commit `adf6595`) was reviewed, hardened (`load_jsonl` now rejects unknown fields and checks `actor_id`, `agent_id`, `action`, `reason`, `resource`, and `details` for unredacted content before `AuditEvent` construction; `AuditEvent.__post_init__` now enforces sorted unique `details` keys and primitive/bounded/printable values; `docs/architecture/audit-log.md` corrected to 8-digit zero-padded `evt-00000001`), and locally validated (`uv run ruff check` passed; `uv run pytest tests/test_audit.py tests/test_security_boundaries.py -q` -> 60 passed). Pending commit/merge to `main`.
- Phase 5 — Agent Runtime & Worker Engine: **8/8 tasks complete and closed**. Phase 6 — Security & Tool System: **8/8 tasks complete (`feature/p6-audit` commit `86a64c7`, pending merge to `main`)**. Phase 7 — Management API: **7/7 tasks complete (`feature/p7-api-design`, pending merge to `main`)**. The project Roadmap contains 131 tasks: **76 complete, 55 remaining** (about 58%); **8 of 15 phases are complete (`p0`–`p7`)**.
- `p7-api-design`, `p7-auth`, `p7-agent-api`, `p7-task-api`, `p7-execution-api`, `p7-docs`, and `p7-tests` are implemented and locally validated:
  - ADR `docs/decisions/0022-management-api-versioning-and-auth.md` and `docs/architecture/api-contract.md` establish `/api/v1` versioning, unversioned `GET /health`, `X-API-Version: 1`, `X-Request-ID`, uniform error envelope, and SHA-256 constant-time bearer-token scope auth (fail-closed, `127.0.0.1` default binding).
  - Routers added under `src/agent/api/`: `errors.py`, `auth.py`, `deps.py`, `meta.py`, `agents.py`, `tasks.py`, `executions.py`; wired into `src/agent/main.py`.
  - Validation passed: `uv run ruff check src/agent/api src/agent/main.py tests/test_api_agents.py tests/test_api_tasks_executions.py` (`All checks passed!`) and `uv run pytest tests/test_api_agents.py tests/test_api_tasks_executions.py tests/test_health.py -q` (8 passed).
- `p5-shutdown` accepted and merged through PR #40 as `ff4d806b9400e23d19d73247886918c77de8c2ab`; exact validated head `4c1ad817479377e5355a424a9464b36f604c5bec`.
- `p5-tests` accepted and merged through PR #41 as `8b22b038fdb37e60b9b323e85765a940ecf63d5e`; exact validated head `dfebd85b0ff0f2f3c9cb1a69e9c91cf19d390f9c`. Exact-SHA validation passed (163 passed, 0 failed, 1 skipped); CI run `51547539235` succeeded. PostgreSQL integration was skipped because `AGENT_TEST_POSTGRES_URL` was not configured.
- Phase 5 is formally closed. Phase 6 and Phase 7 are complete on feature branches (pending merge into `main`). The next unchecked Roadmap task is `p8-logs` (Phase 8 — Monitoring & Observability).
- PR #42 (`feature/p6-tools`) was independently reviewed and squash-merged. Validated head: `1585c90f32a6d2182fb973826906f47c525ce965`; merge commit: `962bf12afbc6dbadcb4aad441597a3ac8d52ce35`. The implementation adds a trusted-core in-memory Tool Registry, immutable versioned descriptors, required-permission declarations, operation classification, fail-closed exact-version lookup, deterministic metadata listing, focused tests, and architecture documentation.
- Security boundaries: permission declarations are metadata, not grants; the Registry has no invocation API and exposes metadata only. Third-party Plugin execution remains disabled under ADR 0007 until tested OS-level isolation exists. The `core.*` namespace is an identifier convention, not proof of handler provenance; Registry access must remain restricted to trusted core composition/wiring. Permission evaluation, approval, audit, secrets, filesystem/network controls, and sandbox work remain in their own ordered tasks.
- The authoritative Roadmap was synchronized after Phase 7 validation: 131 tasks, 76 checked, 55 remaining; Phase 5 8/8; Phase 6 8/8; Phase 7 7/7; 8 of 15 phases complete (`p0`–`p7`). No title, task, order, phase, or acceptance criterion changed.
- Governance (updated 2026-12-26): Mehdi authorized the Manager Captain (Capy) to take the project forward alone — implementation, validation, independent review of diffs, Git operations (commit, push, PR, squash merge) and Roadmap/State synchronization. ChatGPT review is deferred to an end-of-project section-by-section review that produces a Roadmap v2 document, followed by reviews from other tools. Freebuff is validation-only and must not edit, commit, push, branch, merge, or change Roadmap checkboxes.
- This snapshot supersedes older status summaries below where they conflict. Older sections remain as historical audit records and are not the current project status.

- Last updated: 2026-12-26
- Updated during: p6-permissions acceptance, squash merge, exact-head CI/validation review, and official Roadmap/State synchronization (2026-12-26).
  PR #12 (branch `docs/project-state-p2-adr-post-merge`) was merged into
  `main`; its merge commit is
  `826881206fead6dcfc444a057ad34607ebe163fa`. Post-merge verification on
  `main` confirmed HEAD at that SHA and a clean working tree. The five
  CI-equivalent commands passed: `uv sync --locked`, `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run pytest` (1 passed), and `uv build`.
  The only file changed by PR #12 relative to PR #11's merge was
  `PROJECT_STATE.md`; `docs/roadmap/Agent_Roadmap.html` was unchanged
  (131 tasks, 36 checked, 95 remaining; SHA-256
  `5c87824eac89fb0ef699f0adf10b1c29bc31d9c407521827cae6952066bc6c20`).
  This is a project-state/verification record only; it does not complete or
  start any roadmap task.
  Current review update: Phase 2 `p2-review` was technically accepted by the
  technical lead as **PASS WITH NON-BLOCKING FINDINGS** against baseline
  `d97037ca898e84e03b1ea0ee6fbfabb5a2cb2d12`. The only finding is F-01 historical completeness: ADR 0003 lists
  the original six core concepts, while Event and Message were introduced later
  in ADR 0013; this is not a current contradiction and ADR 0003 must not be
  retroactively changed. ADR 0013 remains Proposed (review pending; transport
  and storage deferred). Evidence and limitations are recorded in section 23.
  The roadmap checkbox is synchronized by this closure PR; Phase 2 is not formally
  closed on `main` until independent PR review and merge. Phase 3 is not authorized.
  Mission `p2-adr` was completed on `main` through PR #11
  (`docs/p2-adr-tick`), squash-merged as
  `44f803a2ad1b975fe62bbcef5a8ec6d726732e1d`.
  The p2-adr acceptance criteria were verified (domain model documented with
  fields, states, invariants, ownership consistent with the phase acceptance
  criteria; the state machine lists every state and allowed transition, and
  every other transition is forbidden and explicitly rejected; new decisions
  are recorded in sequential ADRs), an independent 13-ADR audit was accepted,
  a domain-model review was accepted, audit findings I-1 (false positive) and
  I-2/I-3 (not blockers) were recorded, ADR 0013 stays Proposed, and no
  architectural correction and no new ADR is needed. Only the `p2-adr`
  checkbox was ticked in `docs/roadmap/Agent_Roadmap.html`. Roadmap after the
  tick: 131 tasks, 36 checked, 95 remaining, Phase 0 12/12, Phase 1 16/16,
  Phase 2 8/9; SHA-256
  `5c87824eac89fb0ef699f0adf10b1c29bc31d9c407521827cae6952066bc6c20`.
  PR #11 is merged and closed. The squash merge commit is on `main`.
  Post-merge verification confirmed local `main` and `origin/main` at
  `44f803a2ad1b975fe62bbcef5a8ec6d726732e1d`, with a clean working tree.
  The following verification commands all succeeded: `uv sync --locked`,
  `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`
  (1 passed), and `uv build`.
  The build generated distribution artifacts under the ignored `dist/`
  directory. No implementation, schema, API, runtime, or test changes were
  made during post-merge verification.
  Mission `p2-adr` is approved, completed, and merged. The next mission is
  `p2-review`, which has not started and requires a separate technical-lead
  authorization. Historical state (2026-12-22,
  before this tick): `p2-lifecycle` was architecture approved and roadmap-closed on
  the branch, with PR #8 open and unmerged and `main` at
  `1319b393ec54ae154c02a48e2d0f7cb67584063b`. A
  Sourcery review of PR #8 left eight comments; all eight were addressed on the
  branch. The final one, the per-capability Plugin activation scope, was approved by
  the architect on 2026-12-22 (global Plugin lifecycle with per-Agent capability
  configuration) and recorded in `docs/architecture/domain-model.md`, as recorded in
  section 16. Historical
  state (2026-12-22, before roadmap closure): `p2-lifecycle` was architecture
  approved, awaiting roadmap tick authorization, with roadmap 131 tasks, 34
  checked, 97 remaining, SHA-256 `8898b89e0eb637910ccfb9aa7ab698a7dbcdc2a358547a04d8faa430d4e7599f`.
  Historical
  state (2026-12-21): changes were uncommitted in the working tree because the original
  mission prohibited commit, push, PR, and merge; that state ended with commit
  `4e143137853acfe77235b8fbc84613ef3ed15956`.
-   Status source: `git fetch` and direct inspection of the local repository, remote GitHub
  state, GitHub API, and GitHub Actions runs on 2026-12-22.
- Historical verified `main` HEAD (at the previous consistency update):
  `95e25588963ed5070c18feb2877ca053969311df`
  (post-merge reconciliation commit for PR #4; parent
  `d948bd9f3d0a761139bace2e388cd4b716e6449b`; CI run 50791034371, success). This consistency
  fix changes only `PROJECT_STATE.md`. Current `main` HEAD: the commit that updates
  this file; its SHA and CI run are recorded in the final report because this file
  cannot contain the SHA of its own commit. Earlier verified
  state: PR #4 squash merge commit
  `d948bd9f3d0a761139bace2e388cd4b716e6449b` (single parent
  `05a4765e6949dee5318f5d340320ea2ee93f65e7`; CI run 50790000210, success). Earlier
  verified states: `main` at `05a4765e6949dee5318f5d340320ea2ee93f65e7` (CI run 50783335829,
  success); `main` at `742bfc5eec8dd39ed60d9b2211ae961adf158e1f` (PR #3 merge
  commit, CI run 50782386341, success); `main` at
  `59c7acc5b183640b57f64b5ea19d2c83d6791594` (CI run 50774635080,
  success); `main` at `90451c4b1286ba46bfa5b9c99b5453f53ca1628e` (CI run 50773277579,
  success); PR #2 merge commit `632eb52fe93d8c39718d3bb4916172ccb1ea150b` (CI run 50772867522,
  success); PR #2 closure head `2b004e59ab9987d4517936a2840caff56fa9ecd3` (CI run
  50772686150, success); `27d36d91186b6a548d6749fd0c6bd3422713912a` (CI run 50762020928,
  success); PR #1 merge commit `666cf597fa31955a73ec1b3f0dcfea491fc2b274` (CI run
  50754550488, success).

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
- Integration branch: `main`. PR #11 (`p2-adr` documentation/roadmap closure)
  is merged and closed by squash merge. Its merge commit is
  `44f803a2ad1b975fe62bbcef5a8ec6d726732e1d`.
  The merge incorporated the `p2-adr` roadmap checkbox and the associated
  project-state update into `main`. Post-merge verification confirmed local
  `main` and `origin/main` at the merge commit, with a clean working tree.
  PR #5 is merged into `main` as merge commit `7adc57670a180b0be305f86cda8302fa0731bf72`
  (CI run 50899238006, success). PR #6 (`p2-events`) is merged into `main` as squash
  merge commit `38e1e3f8cca51cae672866aae698f7ce9078f1ae` (CI run 50912037773, success).
  PR #7 (`p2-plugin-contract`) is merged into `main` as squash merge commit
  `b2fca1fb3c36668e728b8f88056dbb9c89a4bc3b` (CI run 50922110944, success). PR #8
  (`p2-lifecycle`) is merged into `main` as squash merge commit
  `a63a959f179d817fc841163f6f231aade03f5a2f` (CI run 50941438190, success).
  `feature/p2-lifecycle-contract`, `feature/p2-plugin-contract`, and
  `feature/p2-events-contract` are historical merged branches (not deleted).
- Historical verified `main` HEAD (at the previous consistency update):
  `95e25588963ed5070c18feb2877ca053969311df` (the post-merge reconciliation commit
  for PR #4; CI run 50791034371, success).
- Historical merged branches that still exist and are not active:
  `feature/p2-lifecycle-contract` (Phase 2 `p2-lifecycle`, merged by PR #8 as squash merge
  commit `a63a959f179d817fc841163f6f231aade03f5a2f`),
  `feature/p2-plugin-contract` (Phase 2 `p2-plugin-contract`, merged by PR #7 as squash merge
  commit `b2fca1fb3c36668e728b8f88056dbb9c89a4bc3b`),
  `feature/p2-events-contract` (Phase 2 `p2-events`, merged by PR #6 as squash merge commit
  `38e1e3f8cca51cae672866aae698f7ce9078f1ae`),
  `feature/p2-worker-contract` (Phase 2 `p2-worker`, merged by PR #5 as merge commit
  `7adc57670a180b0be305f86cda8302fa0731bf72`),
  `feature/p2-execution-contract` (Phase 2 `p2-execution`, merged by PR #4 as squash commit
  `d948bd9f3d0a761139bace2e388cd4b716e6449b`), `feature/p2-task-contract` (Phase 2
  `p2-task`, merged by PR #3 as `742bfc5eec8dd39ed60d9b2211ae961adf158e1f`),
  `feature/p2-agent-mission-2.1` (Phase 2 `p2-agent`, merged by PR #2 as
  `632eb52fe93d8c39718d3bb4916172ccb1ea150b`), and `feature/initial-bootstrap`
  (merged into `main` by PR #1 in Phase 1; branch not deleted).
- Remote: `origin` -> https://github.com/bagheri135/Agent.git
- Python package name: `agent`, version `0.1.0`
- License file: `LICENSE` (Apache-2.0)
- Approved roadmap: `docs/roadmap/Agent_Roadmap.html` (version 1.0, 15 phases, 131 tasks;
  SHA-256 `5c87824eac89fb0ef699f0adf10b1c29bc31d9c407521827cae6952066bc6c20` after checking
  the approved task `p2-adr` was checked during roadmap closure on branch
  `docs/p2-adr-tick` and subsequently merged into `main` through PR #11
  (131 tasks, 36 checked, 95 remaining, Phase 0 12/12, Phase 1 16/16,
  Phase 2 8/9; only the `p2-adr` checkbox changed); before that tick the
  hash was `1f0dbe645333a7846df7433ea8b5532dabb6044915cd238c204244f5349bbae5` after
  checking the approved task `p2-lifecycle` in roadmap closure on branch
  `feature/p2-lifecycle-contract` (131 tasks, 35 checked, 96 remaining, Phase 0 12/12,
  Phase 1 16/16, Phase 2 7/9; only the `p2-lifecycle` checkbox changed); before that tick
  the hash was `8898b89e0eb637910ccfb9aa7ab698a7dbcdc2a358547a04d8faa430d4e7599f` after
  checking the approved task `p2-plugin-contract` (131 tasks, 34 checked, 97 remaining,
  Phase 0 12/12, Phase 1 16/16, Phase 2 6/9; only the `p2-plugin-contract` checkbox
  changed); before that
  tick the hash was `6462e5bb108d2b3ff7fda063d2b0db56b3ef043d3a0bdf79fdb2411b5c2df2b2` after
  checking the approved task `p2-events` (131 tasks, 33 checked, 98 remaining, Phase 0
  12/12, Phase 1 16/16, Phase 2 5/9; only the `p2-events` checkbox changed); before that
  tick the hash was
  `5eb0ecfd040f987510d28babb322006927acf9fc5a6b52d11c2714343cc83e62` after checking
  the approved task `p2-worker` in closure prep on branch `feature/p2-worker-contract`,
  now on `main` through PR #5 (131 tasks, 32 checked, 99 remaining, Phase 0 12/12,
  Phase 1 16/16, Phase 2 4/9; only the `p2-worker` checkbox changed); before that tick the
  hash was
  `e102da4f5dfdda22933c21c89fc4ee08eb5e26406dd3f735aed566be8d3e9354` after checking
  the approved task `p2-execution`, now on `main` through PR #4 (131 tasks, 31
  checked, Phase 0 12/12, Phase 1 16/16, Phase 2 3/9); before that tick the hash was
  `efa2dba7613a629498edd9cab5bb71693b952ecd8b844a933216be8b9339e525` (131 tasks, 30 checked,
  Phase 2 2/9, after checking the approved task `p2-task`); before that tick the hash
  was `53126f7d28594bad6dbb59755d5089c5225fe7038cbe94267cd336fadea0f121` after the
  post-merge consistency correction (131 tasks, 29 checked, Phase 2 1/9); before that
  correction the hash was
  `c1784817053654401f51baae8d4df1f87912eaf85b81fbbab864edef805c5266` (after checking the
  approved task `p2-agent`); before that tick the hash was
  `99a3dbdf47b5713fb45a4fec4583583afb789b20121018f6325c6a674a873231` (28 checked, Phase 2
  0/9) and earlier hashes were
  `a7d448b0e682e6b1e040545757f0f127c836781cada64ae78a644e73ebe2d2c6`,
  `da2f6ac3a08c4941d801d25ec043acf185303b2c9e30b6eb1ea19e4255682148` (after checking
  `p1-merge`) and `9a825bd060ea0f53361a2cdff3df1154088e6dee0037d4eef5988ddfb9146fdb` (before
  that tick)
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
- Phase 1 (Foundation): **Completed and closed** on 2026-12-21. Its roadmap shows 16 of 16
  tasks checked. The code is implemented and passes local checks and CI. PR #1 was taken
  out of Draft and merged into `main` as merge commit
  `666cf597fa31955a73ec1b3f0dcfea491fc2b274`; CI is green on `main` after the merge.
- Phase 1 task status:
  - `p1-pr-head`: verified (local HEAD, remote branch HEAD, and PR #1 head all equal) and
    checked in the repository roadmap.
  - `p1-security-setting`: implemented, independently reviewed and approved on 2026-12-20,
    and checked in the repository roadmap. GitHub Private Vulnerability Reporting is
    enabled and was verified as enabled.
  - `p1-merge`: completed. With the user's explicit approval, PR #1 was marked ready and
    merged into `main` on 2026-12-21 by merge commit
    `666cf597fa31955a73ec1b3f0dcfea491fc2b274` (CI run 50754550488 on `main`: success). The
    checkbox is checked in the repository roadmap.
- Historical note (superseded by the current authoritative snapshot above): at the time this earlier Phase 1 entry was written, no application feature from the roadmap existed beyond the Phase 1 foundation.
- Phase 2 (Core Architecture & Domain Model) started on 2026-12-21 after explicit
  authorization. Mission 2.1 (`p2-agent`, «تعریف موجودیت Agent، هویت، پیکربندی و
  وضعیت‌ها») is **approved and closed**. The technical lead approved reviewed head
  `eefa4bc392e336221911ef94a7d2409eaae30ffb`; the roadmap checkbox `p2-agent` is checked;
  PR #2 was merged into `main` with a merge commit. The work is documentation only.
- Phase 2 task status:
  - `p2-agent`: approved by the technical lead on 2026-12-21 after independent review,
    remediation of all 13 Sourcery findings, and Sourcery approval of the same head. It is
    checked in the repository roadmap.
  - `p2-task` — «تعریف Task، ورودی، خروجی، اولویت و سیاست تکرار»: **approved and closed
    as a mission** by the technical lead on 2026-12-21 after independent review at PR #3
    head `7b6a81de328190c9211137d992ebfa2ba994d024`. It is documentation only (Task
    contract in `docs/architecture/domain-model.md`). PR #3 was merged into `main` by the
    technical lead as merge commit `742bfc5eec8dd39ed60d9b2211ae961adf158e1f` on
    2026-12-21; CI run 50782386341 on that SHA succeeded. Its roadmap checkbox `p2-task`
    is checked on `main`.
  - `p2-execution` — «تعریف Execution، نتیجه، لاگ، خطا و زمان‌بندی اجرا»: **approved,
    closed as a mission, and merged** by the technical lead on 2026-12-21. The contract was
    approved after independent review of the actual PR #4 diff at PR head
    `b1a8e9a143558e33e4ab30fe14b5d02f40dab65d`. It is documentation only (Execution
    contract in `docs/architecture/domain-model.md`). PR #4 was merged into `main` as
    squash merge commit `d948bd9f3d0a761139bace2e388cd4b716e6449b` at
    2026-12-21T11:24:38Z; CI run 50790000210 on that commit succeeded. Its roadmap checkbox
    `p2-execution` is checked on `main`.
  - `p2-worker` — «تعریف Worker، ظرفیت، سلامت و چرخه عمر»: **approved, closed, and
    merged** (documentation-only mission). ChatGPT approved the technical content on
    2026-12-21 at head `856cb09ab3466f77299fc7c034fff5a22410d992` (CI run 50897073260,
    success). PR #5 was merged into `main` as merge commit
    `7adc57670a180b0be305f86cda8302fa0731bf72` (single parent
    `0f7ae1d46367a4bdaf291e91714c7b36b7ea9c8a`) at 2026-12-21T21:07:03Z; CI run
    50899238006 on the merge commit succeeded. Branch `feature/p2-worker-contract`,
    baseline `main` at `0f7ae1d46367a4bdaf291e91714c7b36b7ea9c8a` (CI run 50817173954,
    success); scope `docs/architecture/domain-model.md`, `PROJECT_STATE.md`, and only the
    `p2-worker` checkbox in the roadmap. The `p2-worker` checkbox is checked on `main`.
  - `p2-events` — «تعریف Event، پیام‌ها و ارتباط میان اجزا»: **approved, closed, and
    merged** (documentation-only mission). PR #6 was squash-merged into `main` as merge
    commit `38e1e3f8cca51cae672866aae698f7ce9078f1ae` (single parent
    `14a6f502cb8c83ffabd167dbd7e583fbce8075b4`) at 2026-12-21T22:14:32Z; CI run
    50912037773 on the merge commit succeeded. Branch `feature/p2-events-contract`,
    baseline `main` at `14a6f502cb8c83ffabd167dbd7e583fbce8075b4` (CI run 50900906757,
    success); scope `docs/architecture/domain-model.md`,
    `docs/architecture/security-model.md`,
    `docs/architecture/data-retention-and-recovery.md`,
    `docs/decisions/0013-events-and-messages.md`, and `PROJECT_STATE.md`. The `p2-events`
    checkbox is checked on `main`.
  - Phase 2 review `p2-review` was accepted on 2026-12-22 as PASS WITH NON-BLOCKING FINDINGS and merged via PR #14; all 9 of 9 Phase 2 tasks are checked in the
    repository roadmap (`p2-agent`, `p2-task`, `p2-execution`, `p2-worker`, `p2-events`,
    `p2-plugin-contract`, `p2-lifecycle`, and `p2-adr`). `p2-plugin-contract` was approved, closed, and merged by PR #7 (squash
    merge commit `b2fca1fb3c36668e728b8f88056dbb9c89a4bc3b`; CI run 50922110944, success);
    the roadmap checkbox is checked on `main`. `p2-lifecycle` — «طراحی State Machine و
    انتقال‌های مجاز وضعیت» — is approved, closed, and merged by PR #8 (squash merge commit
    `a63a959f179d817fc841163f6f231aade03f5a2f`; CI run 50941438190, success); its roadmap
    checkbox is checked on `main`; closure evidence is in section 16. `p2-adr` — «ثبت مدل دامنه و تصمیمات در مستندات و ADR» — is approved,
    completed, and merged into `main` by PR #11 (squash merge commit
    `44f803a2ad1b975fe62bbcef5a8ec6d726732e1d`); its roadmap checkbox is
    checked on `main`. Later Phase 2 tasks are not started.

## 5. Current Approved Phase

- Phase 2 — Core Architecture & Domain Model: **Completed and closed** on 2026-12-22 after technical review `p2-review` received PASS WITH NON-BLOCKING FINDINGS and PR #14 was merged into `main` as squash commit `30efa3750a3f08a75552599b6defa3d7743dc56b`. All 9 of 9 Phase 2 roadmap tasks are checked.
- Next phase: **Phase 3 — Database & Agent Registry** is the next roadmap phase, but its first task is not yet authorized; it requires a separate technical-lead mission approval. Missions `p2-agent`, `p2-task`,
  `p2-execution`, `p2-worker`, `p2-events`, `p2-plugin-contract`, and `p2-lifecycle` are
  approved, closed, and merged. `p2-adr` — «ثبت مدل دامنه و تصمیمات در مستندات و ADR» — is approved,
  completed, and merged into `main` by PR #11 (squash merge commit
  `44f803a2ad1b975fe62bbcef5a8ec6d726732e1d`); its roadmap checkbox is
  checked on `main`. PR #3 (`p2-task`) is merged
  into `main` as merge commit `742bfc5eec8dd39ed60d9b2211ae961adf158e1f`; CI run 50782386341
  on the merge commit succeeded. PR #5 (`p2-worker`) is merged into `main` as merge commit
  `7adc57670a180b0be305f86cda8302fa0731bf72`; CI run 50899238006 on the merge commit
  succeeded. PR #6 (`p2-events`) is squash-merged into `main` as merge commit
  `38e1e3f8cca51cae672866aae698f7ce9078f1ae`; CI run 50912037773 on the merge commit
  succeeded. PR #7 (`p2-plugin-contract`) is squash-merged into `main` as merge commit
  `b2fca1fb3c36668e728b8f88056dbb9c89a4bc3b`; CI run 50922110944 on the merge commit
  succeeded. PR #8 (`p2-lifecycle`) is merged into `main` as squash merge commit
  `a63a959f179d817fc841163f6f231aade03f5a2f`; CI run 50941438190 on the merge commit
  succeeded.
- Mission `p2-execution`: the Execution contract is approved by the technical lead and
  merged through PR #4 as squash merge commit
  `d948bd9f3d0a761139bace2e388cd4b716e6449b` (parent
  `05a4765e6949dee5318f5d340320ea2ee93f65e7`) at 2026-12-21T11:24:38Z. CI run 50790000210
  on the merge commit succeeded.
- Mission `p2-worker`: the Worker contract (identity, ownership, capacity, health,
  lifecycle, and Execution coordination) in `docs/architecture/domain-model.md` is approved
  by ChatGPT on head `856cb09ab3466f77299fc7c034fff5a22410d992` (CI run 50897073260, success),
  closed in closure prep, and merged through PR #5 as merge commit
  `7adc57670a180b0be305f86cda8302fa0731bf72` at 2026-12-21T21:07:03Z (CI run 50899238006,
  success). The `p2-worker` checkbox is checked on `main`.
- Mission `p2-events`: the Event, Message, and inter-component communication contract in
  `docs/architecture/domain-model.md`, with aligned security and retention rules and
  proposed ADR 0013, is approved, closed, and merged through PR #6 as squash merge commit
  `38e1e3f8cca51cae672866aae698f7ce9078f1ae` (parent
  `14a6f502cb8c83ffabd167dbd7e583fbce8075b4`) at 2026-12-21T22:14:32Z; CI run 50912037773 on
  the merge commit succeeded. Independent review resolved the four documentation inconsistencies:
  Message has no `metadata` field and metadata rules apply only to Event metadata; Message
  `correlation_id` and `causation_id` are separate fields; `causation_id` reference
  validation and retention depend on the future transport and storage design. Branch
  `feature/p2-events-contract` (not deleted; historical merged branch); baseline `main` at
  `14a6f502cb8c83ffabd167dbd7e583fbce8075b4`; the `p2-events` checkbox is checked on `main`.
- Closed phases: **Phase 0 — تثبیت محصول و معماری** (closed by the independent architectural
  reviewer on 2026-12-20), **Phase 1 — Foundation — زیرساخت اولیه** (closed on 2026-12-21
  after PR #1 was merged into `main` as `666cf597...`), and Mission 2.1 (`p2-agent`,
  approved and closed on 2026-12-21; the Phase 2 phase itself stays open).
- Last closed mission: `p2-adr` — «ثبت مدل دامنه و تصمیمات در مستندات و ADR» —
  is approved, completed, and merged into `main` through PR #11
  (squash merge commit `44f803a2ad1b975fe62bbcef5a8ec6d726732e1d`).
  Its roadmap checkbox is checked on `main`.
  Next step: Phase 3 task `p3-db-design` — «طراحی Schema و روابط دیتابیس» — is the next planned task, but it remains unauthorized and unstarted until a separate technical-lead mission prompt.

## 6. Phase-by-Phase Progress

All 15 phases from the approved roadmap, in roadmap order:

| Phase | Title (from roadmap) | Roadmap tasks | Status | Evidence / note |
| --- | --- | --- | --- | --- |
| Phase 0 | تثبیت محصول و معماری | 12 | Completed and closed | Approved and closed by the independent architectural reviewer on 2026-12-20; roadmap shows 12/12 tasks checked |
| Phase 1 | Foundation — زیرساخت اولیه | 16 | Completed and closed | `src/agent/`, `tests/`, CI workflow; PR #1 merged into `main` as `666cf597...` on 2026-12-21; roadmap shows 16/16 tasks checked |
| Phase 2 | Core Architecture & Domain Model | 9 | Completed and closed | `p2-agent`, `p2-task`, and `p2-execution` merged (PR #4 squash merge `d948bd9...`); `p2-worker` approved, closed, and merged by PR #5 (merge commit `7adc576...`); `p2-events` approved, closed, and merged by PR #6 (squash merge `38e1e3f...`); `p2-plugin-contract` approved, closed, and merged by PR #7 (squash merge `b2fca1f...`); `p2-lifecycle` approved, closed, and merged by PR #8 (squash merge `a63a959...`); `p2-adr` approved, completed, and merged by PR #11 (squash merge `44f803a2ad1b975fe62bbcef5a8ec6d726732e1d`); roadmap checkbox checked on `main`; PR #14 `p2-review` accepted as PASS WITH NON-BLOCKING FINDINGS and squash-merged as `30efa3750a3f08a75552599b6defa3d7743dc56b`; 9/9 checked |
| Phase 3 | Database & Agent Registry | 8 | Completed and closed | All eight p3-* tasks accepted and merged; roadmap 8/8 |
| Phase 4 | Scheduler & Durable Task Queue | 8 | In progress (6/8) | p4-scheduler, p4-dispatch, p4-intervals, p4-minute, p4-idempotency, and p4-concurrency accepted, merged, and checked; p4-recovery is next |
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

Total: 15 phases, 131 roadmap tasks; 51 tasks are checked in the repository roadmap,
80 remain (Phase 0: 12 of 12; Phase 1: 16 of 16; Phase 2: 9 of 9; Phase 3: 8 of 8;
Phase 4: 6 of 8; Phases 5-14: 0).
All 51 checked tasks are in the repository roadmap and on `main`.
The latest checked task is `p4-concurrency`, accepted and merged by PR #31
(squash merge commit `599762b126bad2395543d1abf8f39e3068b1ce73`).
Roadmap checkbox process: the assistant reviews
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
explicitly approved tasks (the six Phase 0 tasks, `p1-pr-head`, `p1-security-setting`, and
`p1-merge`).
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
- Scope reference: `docs/roadmap/Agent_Roadmap.html` (scope and structure unchanged;
  exactly 36 approved checkbox attributes are checked: `p0-vision`, `p0-scope`,
  `p0-public`, `p0-modular`, `p0-plugin`, `p0-state-rule`, `p0-state-file`,
  `p0-domain`, `p0-security`, `p0-adr`, `p0-acceptance`, `p0-recovery`,
  `p1-public-repo`, `p1-license`, `p1-python`, `p1-fastapi`, `p1-config`,
  `p1-tests`, `p1-ruff`, `p1-ci`, `p1-build`, `p1-docs`, `p1-line-endings`,
  `p1-httpx2`, `p1-pr-desc`, `p1-pr-head`, `p1-security-setting`, `p1-merge`,
  `p2-agent`, `p2-task`, `p2-execution`, `p2-worker`, `p2-events`,
  `p2-plugin-contract`, `p2-lifecycle`, and `p2-adr`).
- Architecture documents: overview, domain model, security model, phase acceptance criteria
  (all 15 phases), data retention and recovery, ADRs 0001-0013 (ADR 0013 remains Proposed),
  and this file.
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
- Phase 2 Mission 2.1 (`p2-agent`, approved and closed, documentation only): the Agent
  entity contract in `docs/architecture/domain-model.md` was expanded. It defines identity
  (`agent_id` UUID, mutable `name`, optional `description`), configuration ownership,
  validation, defaults and versioning (`schema_version`, `revision`), the lifecycle states
  (`created`, `disabled`, `enabled`, `archived`) with an explicit transition table, the
  invariants, the security rules for agent configuration, and the boundary between domain
  concepts and future persistence or API code. After independent review it also defines:
  atomic accepted changes with their timestamps; configuration and lifecycle
  compare-and-set; fencing of new Task assignment and Execution start after
  Disable/Stop/Archive; Schedule suppression without backlog for disabled or archived
  Agents; Archive preconditions (disabled, all Tasks final, all Schedules non-active);
  `archived_at` if and only if archived; permission-grant attribution and no self-grant;
  the single retry term `max_attempts` (total attempts including the first); atomic
  normalized-name uniqueness; `revision` never reused across restore; and an explicit local
  operator request as the human decision before Phase 6 approval and audit exist.
- Phase 2 Mission `p2-task` (approved and closed as a mission on 2026-12-21, documentation
  only; PR #3 merged as `742bfc5eec8dd39ed60d9b2211ae961adf158e1f`): the Task contract in
  `docs/architecture/domain-model.md`
  was expanded. It now defines Task identity, ownership,
  timestamps, provenance, task type and version; the input and output payload contract with
  validation, size limits, immutability, and the secrets rule; the six-state Task lifecycle
  with an explicit transition table, cancellation boundary, and invariants; the priority
  domain (`1` to `5`, default `3`, deterministic FIFO by `queue_seq`); the retry policy
  (`max_attempts` `1` to `10` default `3`, exponential delay with no jitter, error classes,
  precedence, immutability); and duplicate-prevention boundaries. It also completes the
  Agent `task_defaults` keys (`priority`, `max_attempts`) and aligns the Execution retry
  wording and Schedule duplicate-prevention cross-reference.
- Phase 2 Mission `p2-execution` (approved, closed, and merged on 2026-12-21 through PR
  #4; documentation only): the Execution contract in `docs/architecture/domain-model.md`
  was expanded. It now defines Execution identity,
  ownership, and invariants; the six-state lifecycle (`created`, `leased`, `running`,
  `succeeded`, `failed`, `cancelled`) with a complete transition table where `expired` is
  no longer a state (lease expiry is an event leading to final `failed` with error kind
  `lease_expired`); timing fields and intervals; the `timeout_seconds` timeout policy
  (`1` to `86400`, default `300`, Agent key `task_defaults.timeout_seconds`, deadline from
  `started_at`, bounded grace period); the result contract; logs and diagnostics; the
  error record contract; retry, cancellation, and fencing rules; and deferred boundaries.
  It also adds `timeout_seconds` to the Agent `task_defaults` and Task contracts and
  aligns the Worker lease-expiry wording.
- Phase 2 Mission `p2-plugin-contract` (approved, closed, and merged on 2026-12-21 through
  PR #7 as squash merge commit `b2fca1fb3c36668e728b8f88056dbb9c89a4bc3b`; CI run
  50922110944, success; documentation only; roadmap checkbox checked on `main`): the
  conceptual Plugin, Extension Point, and Permission contract is defined in
  `docs/architecture/domain-model.md` and aligned in `docs/architecture/security-model.md`.
  It defines the Plugin boundary and its separation from Agent, Worker, internal core
  components, and security principals; Extension Points as core-owned versioned seams and
  the boundary between supported extensibility and internal implementation; and Permission
  in relation to Plugin identity, capabilities, requested declarations, explicit grants,
  effective permission, allowed operations, and denied behavior. It separates definition,
  grant, and enforcement and preserves least privilege, no implicit Plugin permission,
  core-side enforcement, and Worker/Event/Message boundaries. The full manifest, grant
  schema, permission catalog, runtime, and enforcement remain deferred to Phases 6 and 11.
- Phase 2 Mission `p2-lifecycle` (approved, closed, and merged; documentation only;
  roadmap checkbox ticked on `main`; baseline `main` at
  `1319b393ec54ae154c02a48e2d0f7cb67584063b`; contract commit
  `4e143137853acfe77235b8fbc84613ef3ed15956` and review corrections pushed on branch
  `feature/p2-lifecycle-contract`; PR #8 CLOSED and MERGED as squash merge commit
  `a63a959f179d817fc841163f6f231aade03f5a2f`; Sourcery review remediation complete, with
  the final Plugin activation scope decision approved by the architect on 2026-12-22): the
  cross-entity lifecycle contract is added to `docs/architecture/domain-model.md`. It
  expands Schedule's lifecycle with an explicit state and transition table (transient
  `created`, stored `active`/`suspended`/`completed`/`archived`, one-time completion after
  the sole occurrence is consumed, terminal archival, and read-only Schedules for archived
  Agents) and completes Plugin's lifecycle with explicit transitions
  (`discovered`/`verified`/`installed`/`enabled`/`disabled`/`uninstalled`, re-enable,
  disable-before-uninstall, terminal uninstall). The new `## Lifecycle contract` section
  adds the complete transition matrix for Agent, Task, Schedule, Execution, Worker, Plugin,
  Event record, and Event delivery; terminality and reopening rules; shared rules for valid,
  invalid, repeated, interrupted, and conflicting transitions; cross-entity relationships
  for Agent, Task, Execution, Worker, Event/Message, and Plugin boundaries; 18 invariants;
  explicit decisions and rationale; and deferred implementation boundaries. The Agent,
  Task, Execution, Worker, Event, and Message state models are preserved without new
  states. No executable tests cover the lifecycle contract; atomic transition mechanisms,
  Schedule rescheduling, Plugin update/verification-failure retention, runtime enforcement,
  and repair tooling remain deferred. The first independent architecture review of
  `4e143137853acfe77235b8fbc84613ef3ed15956` required two corrections: an explicit
  normative cross-entity atomicity rule for Task and Execution outcomes, and corrected
  current-state wording in this file. Both corrections are applied on the same branch. A
  follow-up independent review of `6c6261b41348638dee831c5aeac9ef30db34574e` confirmed the
  atomicity section and the state record, and required one remaining correction: reconcile
  the cross-entity outcome table with the existing Task retry policy. `timeout` is no
  longer listed as an unconditional non-retryable or exhausted failure, and the Timeout
  row now covers retryable timeout with attempts remaining and no accepted cancellation
  (Task `running -> queued`), non-retryable timeout or exhausted attempts (Task
  `running -> failed`), and accepted cancellation (Task `running -> cancelled`), with the
  Task transition still atomic with Execution finalization. No state, transition, roadmap
  item, or retry policy changed. This correction is committed and pushed on the same
  branch. The third independent review of `0c40f93e9420ae09979a36b8bbb212873989d851`
  approved the architecture on 2026-12-22. Mission status: approved, closed, and merged
  into `main` by PR #8 (squash merge commit
  `a63a959f179d817fc841163f6f231aade03f5a2f`); the `p2-lifecycle` checkbox is ticked on
  `main`, and all eight Sourcery comments were addressed. Closure evidence and the
  Sourcery remediation record are in section 16.
- Phase 2 Mission `p2-adr` (approved, completed, and merged into `main` by
  PR #11; documentation only; roadmap checkbox `p2-adr` checked on `main`;
  squash merge commit `44f803a2ad1b975fe62bbcef5a8ec6d726732e1d`): the p2-adr
  deliverable «ثبت مدل دامنه و تصمیمات در مستندات و ADR» — the domain model in
  `docs/architecture/domain-model.md` and the ADR entries in `docs/decisions/` —
  was verified against the Phase 2 acceptance criteria: entities are documented
  with fields, states, invariants, and ownership consistent with the phase
  acceptance criteria; every state and allowed transition is listed and every
  other transition is forbidden and explicitly rejected; the ADRs are sequential
  (0001-0013). An independent 13-ADR audit was accepted. A domain-model review
  was accepted. Audit finding I-1 was a false positive; I-2 and I-3 are not
  blockers; ADR 0013 stays Proposed; no architectural correction and no new
  ADR is needed.
- The Worker contract in `docs/architecture/domain-model.md` was expanded: Worker identity
  and ownership (independent of host/process identity), capacity and concurrency (advertised
  at registration, consumed at the Execution lease grant, released at the Execution final
  state, no overcommit), lifecycle states (`starting`, `registering`, `ready`, `draining`,
  `lost`, `stopped`) with transition table and forbidden transitions, task acquisition,
  heartbeat and lease renewal, health and lost handling, coordination with the Execution
  contract (lease ownership, execution start, timeout independence, cancellation,
  completion, stale/fenced update rejection), invariants, recovery, and deferred boundaries.
  Worker identity never grants permissions.
  Technical content approved by ChatGPT on 2026-12-21 at head
  `856cb09ab3466f77299fc7c034fff5a22410d992` (CI run 50897073260, success), closed in
  closure prep, and merged into `main` through PR #5 as merge commit
  `7adc57670a180b0be305f86cda8302fa0731bf72` (CI run 50899238006, success). Architecture
  clarification on 2026-12-21: Worker `lost` detection is
  independent of any single Execution lease expiry and
  is driven only by the Worker heartbeat (`worker_liveness_deadline`); one expired Execution
  lease becomes final `failed` (`lease_expired`) while a healthy Worker stays `ready` or
  `draining`. A `lost` Worker cannot renew leases or apply worker-driven transitions, but
  its existing leases are not ended by the Worker state: each remains governed by its own
  `lease_expires_at` (a lease can still be valid after the Worker is `lost`), and any
  Execution not final before expiry is fenced and becomes final `failed` (`lease_expired`);
  each capacity slot stays held until the Execution reaches a final state.
  `heartbeat_interval` and `lease_duration` are two distinct parameters
  with `lease_duration >= 2 * heartbeat_interval`; lease renewal sets `lease_expires_at` to
  the heartbeat time plus `lease_duration`, and the Worker heartbeat is the only lease
  renewal mechanism.
- Phase 2 Mission `p2-events` (approved, closed, and merged on 2026-12-21 through PR #6;
  documentation only; roadmap checkbox checked): the Event and Message contract in
  `docs/architecture/domain-model.md` defines Events as
  immutable past-tense fact records and Messages as delivery envelopes; identity, type and
  schema version, producer, subject references, occurrence time, correlation and causation
  metadata; the structured payload contract (JSON-compatible, full validation, 64 KiB
  payload limit, safe serialization, explicit secret ban); the event and per-subscriber
  delivery lifecycle (create, publish, consume, acknowledge, fail, duplicate delivery,
  idempotent processing, no ordering guarantee); communication boundaries for Agent, Task,
  Schedule, Execution, Worker, Plugin, and future internal services; reliability and
  recovery rules (state change is atomic with Event recording, delivery failure never rolls
  back state, duplicate-safe consumers, no exactly-once or durable-delivery promise);
  publish/subscribe permissions and spoofing prevention; observability and retention
  boundaries; invariants; and deferred non-goals (broker, transport, queue, schema, catalog,
  retry policy). `security-model.md` adds event/message permission rules,
  `data-retention-and-recovery.md` adds Event record retention and no-secret rules, and
  proposed ADR 0013 records the separation. These rules remain documentation only and have
  no executable tests.
- No database models, tables, migrations, or domain code exist.
- Concrete persistence design is deferred to Phase 3.

## 12. Plugin System Status

- Status: planned; no code exists (Phase 6 and Phase 11 in the roadmap). Conceptual
  Plugin, Extension Point, and Permission contract is approved, closed, and merged under
  `p2-plugin-contract` through PR #7 (squash merge commit
  `b2fca1fb3c36668e728b8f88056dbb9c89a4bc3b`); it is documentation only.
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
- Roadmap SHA-256 at that verification (before checking ): 9a825bd060ea0f53361a2cdff3df1154088e6dee0037d4eef5988ddfb9146fdb

GitHub Actions (verified through `gh run list` on 2026-12-21):

| Commit | Workflow | Result | Run |
| --- | --- | --- | --- |
| `666cf59` | CI (push to `main`, after merge) | success | https://github.com/bagheri135/Agent/actions/runs/50754550488 |
| `3adb2f4` | CI (pull_request) | success | https://github.com/bagheri135/Agent/actions/runs/50709313556 |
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

The last fully verified baseline is `main` at merge commit `666cf59`, which is also the
latest completed CI run listed here. The local validation commands were run on the tree of
`f62c7dd`; the commits after it (`9851abb`, `aeba571`, `8cfcbb3`, `3adb2f4`) change only
`PROJECT_STATE.md`, so the validated code, tests, and CI configuration are unchanged. The
merge of PR #1 added all branch commits to `main`.

Merge and closure record (2026-12-21): with the user's approval, PR #1 was taken out of
Draft and merged into `main` with a merge commit (`gh pr ready 1`, then `gh pr merge 1
--merge`). Merge commit: `666cf597fa31955a73ec1b3f0dcfea491fc2b274`. CI on `main` after the
merge: run 50754550488 (success). After that, only the approved roadmap task `p1-merge`
was checked in `docs/roadmap/Agent_Roadmap.html`. A later documentation sync
(2026-12-21) corrected the static status note in the roadmap so it no longer says that
PR #1 is Draft and unmerged. One more documentation sync (2026-12-21) corrected the
Phase 1 summary status wording and the Phase 1 introduction that still said PR #1 was not
merged; the introduction now records the merge into `main` on 2026-12-21 with merge commit
`666cf597fa31955a73ec1b3f0dcfea491fc2b274`. It also added dated clarifications to two
Phase 0 acceptance statements in `docs/architecture/phase-acceptance-criteria.md` to say
that they describe requirements and evidence at the time Phase 0 was finalized, not the
current repository state; the Phase 0 criteria were not rewritten. No task id, title,
description, order, count, or checkbox was changed. The roadmap SHA-256 is now
`99a3dbdf47b5713fb45a4fec4583583afb789b20121018f6325c6a674a873231` (28 tasks checked,
Phase 0 12/12, Phase 1 16/16). The commit that updates this file contains only this
documentation sync and the `p1-merge` checkbox; a file cannot contain its own commit SHA,
so that SHA and its CI run are recorded in the final report.

Phase 2 Mission 2.1 (`p2-agent`) work record (2026-12-21, in progress): documentation only.
Changed files: `docs/architecture/domain-model.md` and `PROJECT_STATE.md`. No code, test,
dependency, workflow, or roadmap file changed. Phase 2 adds no executable code in this
mission; the existing CI gates (Ruff lint, Ruff format check, Pytest, package build) apply
unchanged. No new ADR was added: the definition refines ADR 0003 and changes no accepted
architecture principle. The roadmap SHA-256 is unchanged:
`99a3dbdf47b5713fb45a4fec4583583afb789b20121018f6325c6a674a873231` (131 tasks, 28 checked,
Phase 0 12/12, Phase 1 16/16, Phase 2 0/9). The mission branch is
`feature/p2-agent-mission-2.1`: commit `ac2290c3bb4e7ed673d4baad0369a912512e286e` was pushed
and PR #2 was opened for review. The final head SHA and its CI run are recorded in the
mission final report because this file cannot contain the SHA of its own commit.

Remediation after independent review (2026-12-21, still documentation only; `p2-agent` stays
in progress and unchecked): all 13 automatic Sourcery review comments on PR #2 were
triaged and accepted as valid; each was resolved in `docs/architecture/domain-model.md`, or
its boundary was defined now and implementation deferred to a named later task. Added
normative rules for atomic accepted changes with their timestamps, configuration and
lifecycle compare-and-set, fencing of new Task assignment and Execution start after
Disable/Stop/Archive, Schedule suppression for disabled or archived Agents without
backlog, Archive preconditions (disabled, all Tasks final, all Schedules non-active),
`archived_at` if and only if archived, permission-grant attribution and no self-grant,
single retry term `max_attempts` (total attempts including the first), atomic normalized
name uniqueness, revision never reused across restore, and clarification that an explicit
local operator request is the human decision before Phase 6 approval and audit exist.
No code, test, workflow, dependency, or roadmap file changed.

Approval and closure record (2026-12-21): the technical lead approved the reviewed head
`eefa4bc392e336221911ef94a7d2409eaae30ffb` after independent review and remediation. Only the
approved roadmap task `p2-agent` was checked in `docs/roadmap/Agent_Roadmap.html`; the
roadmap SHA-256 changed from `99a3dbdf47b5713fb45a4fec4583583afb789b20121018f6325c6a674a873231`
to `c1784817053654401f51baae8d4df1f87912eaf85b81fbbab864edef805c5266` (131 tasks, 29 checked,
Phase 0 12/12, Phase 1 16/16, Phase 2 1/9). This closure update was committed to
`feature/p2-agent-mission-2.1` and pushed to PR #2. PR #2 was merged into `main` with a merge
commit after CI succeeded on the closure head.

Merge record (2026-12-21): closure head `2b004e59ab9987d4517936a2840caff56fa9ecd3`; CI on
the PR head: run 50772686150 (success). PR #2 was merged into `main` with merge commit
`632eb52fe93d8c39718d3bb4916172ccb1ea150b` at 2026-12-21T09:44:07Z using `gh pr merge 2
--merge --match-head-commit 2b004e59ab9987d4517936a2840caff56fa9ecd3`. CI on `main` at the
merge commit: run 50772867522 (success). The branch `feature/p2-agent-mission-2.1` was not
deleted. The follow-up record commit on `main` after the merge (`90451c4`) changed only
`PROJECT_STATE.md`; its CI run 50773277579 succeeded. That commit is the latest verified
repository baseline before this consistency correction.

Post-merge consistency correction (2026-12-21, documentation only): in
`docs/roadmap/Agent_Roadmap.html`, the static note text now says Phase 2 is in progress with
`p2-agent` approved and checked and 1 of 9 Phase 2 tasks complete, and the Phase 2 summary
badge changed from «برنامه‌ریزی‌شده» to «در حال انجام». No checkbox, task id, title,
description, order, phase structure, or scope changed. The roadmap SHA-256 changed from
`c1784817053654401f51baae8d4df1f87912eaf85b81fbbab864edef805c5266` to
`53126f7d28594bad6dbb59755d5089c5225fe7038cbe94267cd336fadea0f121` (131 tasks, 29 checked,
Phase 0 12/12, Phase 1 16/16, Phase 2 1/9, Phases 3-14 0). This file also records the
current branch state and the next authorized task. No code, test,
dependency, or workflow changed.

Phase 2 Mission `p2-task` work record (2026-12-21, documentation only; approved by the
technical lead at PR #3 head `7b6a81de328190c9211137d992ebfa2ba994d024`):
- Verified starting baseline: `main` at `59c7acc5b183640b57f64b5ea19d2c83d6791594` (CI run
  50774635080, success); clean working tree.
- Branch: `feature/p2-task-contract` created from that baseline.
- Allowed and changed files: `docs/architecture/domain-model.md` and `PROJECT_STATE.md`
  only. No code, test, dependency, workflow, ADR, roadmap, security-model,
  acceptance-criteria, or retention file changed.
- Roadmap file and SHA-256 unchanged:
  `53126f7d28594bad6dbb59755d5089c5225fe7038cbe94267cd336fadea0f121` (131 tasks, 29 checked,
  Phase 0 12/12, Phase 1 16/16, Phase 2 1/9). The `p2-task` checkbox stayed unchecked until
  the approval closure-preparation commit.
- Existing CI checks (Ruff lint, Ruff format check, Pytest, package build) apply unchanged
  because this mission adds no executable code. The mission commit, PR, and CI run are
  recorded in the mission final report because this file cannot contain the SHA of its own
  commit.

Approval and closure-preparation record (2026-12-21): the technical lead independently
reviewed and approved the `p2-task` contract at PR #3 head
`7b6a81de328190c9211137d992ebfa2ba994d024`. Only the existing roadmap checkbox `p2-task`
was checked in `docs/roadmap/Agent_Roadmap.html`; the roadmap SHA-256 changed from
`53126f7d28594bad6dbb59755d5089c5225fe7038cbe94267cd336fadea0f121` to
`efa2dba7613a629498edd9cab5bb71693b952ecd8b844a933216be8b9339e525` (131 tasks, 30 checked,
Phase 0 12/12, Phase 1 16/16, Phase 2 2/9, Phases 3-14 0). Task IDs, titles, descriptions,
order, and scope are unchanged. This closure-preparation commit was made on branch
`feature/p2-task-contract` in PR #3 as `fe65f928687caa342bd69b41c192a70a0e47d849`; CI on that
PR head: run 50782004319 (success). Limitation: the documentation contract has no
executable tests, and no Sourcery review was recorded on PR #3.

Merge and reconciliation record (2026-12-21): PR #3 was merged into `main` by the technical
lead as merge commit `742bfc5eec8dd39ed60d9b2211ae961adf158e1f` at 2026-12-21T10:39:40Z
(GitHub mergedAt). The commit has one parent, `59c7acc5b183640b57f64b5ea19d2c83d6791594`, and
carries all PR #3 changes. CI on `main` at the merge commit: run 50782386341 (success). The
branch `feature/p2-task-contract` still exists and was not deleted. Final PR #3 scope:
`docs/architecture/domain-model.md`, `PROJECT_STATE.md`, and
`docs/roadmap/Agent_Roadmap.html` (only the `p2-task` checkbox attribute changed). This
reconciliation commit on `main` changes only `PROJECT_STATE.md`; its SHA and CI run are recorded in the reconciliation report.

Phase 2 Mission `p2-execution` work record (2026-12-21; contract approved, closure prep):
- Verified starting baseline: `main` at `05a4765e6949dee5318f5d340320ea2ee93f65e7` (CI run
  50783335829, success); clean working tree.
- Branch: `feature/p2-execution-contract` created from that baseline. Contract commit:
  `24ddb98379aedb3208b699f4b612c852973c8840`; CI run 50787225979 on that head succeeded
  (check `quality`).
- Contract commit changed `docs/architecture/domain-model.md` and `PROJECT_STATE.md` only.
  No code, test, dependency, workflow, ADR, roadmap, security-model, acceptance-criteria,
  or retention file changed.
- Technical lead approval: the technical lead independently reviewed the actual PR #4 diff
  and approved the Execution contract on 2026-12-21 (reviewed contract head
  `24ddb98379aedb3208b699f4b612c852973c8840`, CI run 50787225979, success).
- Closure preparation (closure-prep commit
  `b1a8e9a143558e33e4ab30fe14b5d02f40dab65d`, CI run 50789538102, success): only the
  existing roadmap checkbox for `p2-execution` was changed to checked in
  `docs/roadmap/Agent_Roadmap.html`, and `PROJECT_STATE.md` was synchronized. No other
  roadmap task, title, item, order, or phase changed. The technical lead verified that
  commit and the tick before merge.
- Roadmap after the tick: SHA-256
  `e102da4f5dfdda22933c21c89fc4ee08eb5e26406dd3f735aed566be8d3e9354`; 131 tasks, 31 checked;
  Phase 0 12/12, Phase 1 16/16, Phase 2 3/9 (`p2-agent`, `p2-task`, `p2-execution`); Phases
  3-14 have 0 checked. The hash before the tick was
  `efa2dba7613a629498edd9cab5bb71693b952ecd8b844a933216be8b9339e525` (131 tasks, 30 checked,
  Phase 2 2/9).
- The three checked Phase 2 tasks are `p2-agent`, `p2-task`, and `p2-execution` on `main`.
- Merge state: PR #4 is closed and merged. The technical lead squash-merged PR #4 into
  `main` as single-parent commit `d948bd9f3d0a761139bace2e388cd4b716e6449b` (parent
  `05a4765e6949dee5318f5d340320ea2ee93f65e7`) at 2026-12-21T11:24:38Z. PR head at merge:
  `b1a8e9a143558e33e4ab30fe14b5d02f40dab65d`. CI run 50790000210 on the merge commit
  succeeded. Post-merge reconciliation on `main` changes only `PROJECT_STATE.md`; its SHA
  and CI run are recorded in the reconciliation final report because this file cannot
  contain the SHA of its own commit. The branch `feature/p2-execution-contract` still
  exists and was not deleted; it is a historical merged branch and not an active mission
  branch.
- Existing CI checks (Ruff lint, Ruff format check, Pytest, package build) apply unchanged
  because this mission adds no executable code.

## 16. Git Branch and Commit Information

Baseline for Phase 2 Mission 2.1 (2026-12-21): `main` at
`27d36d91186b6a548d6749fd0c6bd3422713912a` (CI run 50762020928, success). The mission
branch `feature/p2-agent-mission-2.1` was created from that baseline. Mission commits:
`ac2290c3bb4e7ed673d4baad0369a912512e286e` (Agent definition and state record),
`72c57e65555c274c0a9afd9d0dbb5cdf8f710230` (record PR #2),
`eefa4bc392e336221911ef94a7d2409eaae30ffb` (remediation of the 13 review findings; the
reviewed and approved head), and the closure commit
`2b004e59ab9987d4517936a2840caff56fa9ecd3` that checks `p2-agent` and updates this file. PR
#2 was merged into `main` as merge commit `632eb52fe93d8c39718d3bb4916172ccb1ea150b` (parents
`27d36d91186b6a548d6749fd0c6bd3422713912a` and `2b004e59ab9987d4517936a2840caff56fa9ecd3`).
CI on the closure head: run 50772686150 (success). CI on `main` after the merge: run
50772867522 (success). The follow-up documentation commit on `main` (`90451c4b1286ba46bfa5b9c99b5453f53ca1628e`)
has CI run 50773277579 (success) and is the latest verified baseline recorded in this file
before the post-merge consistency correction. That correction adds one more
`PROJECT_STATE.md` commit on `main`; its SHA and CI run are recorded in the correction
report. No active feature mission branch existed at that historical checkpoint; merged branches were not deleted.
Branch status verified on 2026-12-21 after the `p2-execution` merge: remote branches are
`main`, `feature/initial-bootstrap`, `feature/p2-agent-mission-2.1`,
`feature/p2-task-contract`, and `feature/p2-execution-contract`. The last four are
historical merged branches, not active mission branches. `main` is the only integration
branch; the current `main` HEAD is the commit that updates this file; its SHA
and CI run are recorded in the final report. Historical verified `main`
HEAD (at the previous consistency update) was
`95e25588963ed5070c18feb2877ca053969311df`.

Phase 2 Mission `p2-task` branch record (2026-12-21): branch `feature/p2-task-contract`
created from `main` at `59c7acc5b183640b57f64b5ea19d2c83d6791594`. Reviewed and approved head:
`7b6a81de328190c9211137d992ebfa2ba994d024`. Approval closure-preparation commit:
`fe65f928687caa342bd69b41c192a70a0e47d849` (CI run 50782004319, success on the PR head).
PR #3 was merged into `main` as commit `742bfc5eec8dd39ed60d9b2211ae961adf158e1f` (CI run
50782386341, success). `main` contained `742bfc5` at verification; branch
`feature/p2-task-contract` still exists at `fe65f92` and was not deleted.

Phase 2 Mission `p2-execution` branch record (2026-12-21): branch
`feature/p2-execution-contract` created from `main` at
`05a4765e6949dee5318f5d340320ea2ee93f65e7`. Contract commit
`24ddb98379aedb3208b699f4b612c852973c8840` (CI run 50787225979, success) and the
closure-preparation commit `b1a8e9a143558e33e4ab30fe14b5d02f40dab65d` (CI run 50789538102,
success) are on that branch. PR #4 was squash-merged into `main` as
`d948bd9f3d0a761139bace2e388cd4b716e6449b` (single parent
`05a4765e6949dee5318f5d340320ea2ee93f65e7`) at 2026-12-21T11:24:38Z. The branch
`feature/p2-execution-contract` still exists and was not deleted; it is a historical merged
branch and not an active mission branch.

Phase 2 Mission `p2-worker` closure-prep record (2026-12-21): branch
`feature/p2-worker-contract`, created from `main` at
`0f7ae1d46367a4bdaf291e91714c7b36b7ea9c8a` (CI run 50817173954, success). Technical content
approved by ChatGPT at head `856cb09ab3466f77299fc7c034fff5a22410d992` (CI run
50897073260, success). This closure-prep commit ticks only the `p2-worker` checkbox in
`docs/roadmap/Agent_Roadmap.html` and updates this file; its SHA and CI run are recorded in
the closure-prep final report because this file cannot contain the SHA of its own commit.
Historical status at closure prep: PR #5 had not yet been merged. It was later merged
into `main` as merge commit `7adc57670a180b0be305f86cda8302fa0731bf72` at
2026-12-21T21:07:03Z (CI run 50899238006, success).

Phase 2 Mission `p2-worker` post-merge reconciliation record (2026-12-21): verified with
`git fetch`, `git checkout main`, `git pull --ff-only`, and `git log -1` that `main` HEAD
is merge commit `7adc57670a180b0be305f86cda8302fa0731bf72` (single parent
`0f7ae1d46367a4bdaf291e91714c7b36b7ea9c8a`; message «docs(worker): define Worker contract
(p2-worker) (#5)»; CI run 50899238006, success). No commit exists on `main` after the
merge commit. PR #5 is MERGED (`state: MERGED`, `isDraft: false`, `mergedAt:
2026-12-21T21:07:03Z`); PR head at merge was `06439bfd1c07e3123a09923a0d71483dd6e0c076`.
This reconciliation commit changes only `PROJECT_STATE.md`; its SHA and CI run are
recorded in the reconciliation final report because this file cannot contain the SHA of
its own commit.

Phase 2 Mission `p2-events` branch record (2026-12-21): branch
`feature/p2-events-contract`, created from `main` at
`14a6f502cb8c83ffabd167dbd7e583fbce8075b4` (CI run 50900906757, success). Mission scope is
documentation only: `docs/architecture/domain-model.md`,
`docs/architecture/security-model.md`, `docs/architecture/data-retention-and-recovery.md`,
`docs/decisions/0013-events-and-messages.md`, and `PROJECT_STATE.md`. Contract commit:
`2cb75c3d22367e07a16dbfa246c540b1bd0e73b0` (parent
`14a6f502cb8c83ffabd167dbd7e583fbce8075b4`). PR #6 was squash-merged into `main` as merge
commit `38e1e3f8cca51cae672866aae698f7ce9078f1ae` (single parent
`14a6f502cb8c83ffabd167dbd7e583fbce8075b4`) at 2026-12-21T22:14:32Z (CI run 50912037773,
success); the branch `feature/p2-events-contract` still exists and was not deleted. This
post-merge reconciliation commit changes only `PROJECT_STATE.md`; its SHA and CI run are
recorded in the reconciliation final report because this file cannot contain the SHA of
its own commit.

Phase 2 Mission `p2-plugin-contract` branch record (2026-12-21): branch
`feature/p2-plugin-contract`, created from `main` at
`c424a4377c2b5883f30f1957f76cf96b92e35d94` (CI run 50913425137, success). Mission scope is
documentation only: `docs/architecture/domain-model.md`,
`docs/architecture/security-model.md`, `PROJECT_STATE.md`, and the single existing
`p2-plugin-contract` checkbox in `docs/roadmap/Agent_Roadmap.html` during roadmap closure.
The contract commit SHA and roadmap-closure commit SHA are recorded in the mission final
reports because this file cannot contain the SHA of its own commit. Only
`p2-plugin-contract` is ticked; no other task is changed. PR #7 was squash-merged into
`main` as merge commit `b2fca1fb3c36668e728b8f88056dbb9c89a4bc3b` (single parent
`c424a4377c2b5883f30f1957f76cf96b92e35d94`) at 2026-12-21T23:10:10Z; CI run 50922110944 on
the merge commit succeeded. The branch `feature/p2-plugin-contract` still exists and was
not deleted. This post-merge reconciliation commit changes only `PROJECT_STATE.md`; its SHA
and CI run are recorded in the reconciliation final report because this file cannot contain
the SHA of its own commit.

Phase 2 Mission `p2-lifecycle` branch record (2026-12-21, updated 2026-12-22): branch
`feature/p2-lifecycle-contract`, created from `main` at
`1319b393ec54ae154c02a48e2d0f7cb67584063b`. Mission scope is documentation only:
`docs/architecture/domain-model.md` and `PROJECT_STATE.md`. Historical state (2026-12-21):
changes were uncommitted in the working tree because the original mission prohibited
committing, pushing, opening a PR, merging, and roadmap changes. That state ended with
contract commit `4e143137853acfe77235b8fbc84613ef3ed15956` (parent
`1319b393ec54ae154c02a48e2d0f7cb67584063b`), pushed to
`origin/feature/p2-lifecycle-contract`. Mandatory architecture review corrections are
committed and pushed on the same branch; the correction commit SHA and its parent are
recorded in the correction final report because this file cannot contain the SHA of its own
commit. Historical state before the 2026-12-22 roadmap closure: no PR had been created,
no merge had been made, `main` remained at `1319b393ec54ae154c02a48e2d0f7cb67584063b`, no
roadmap task was ticked, and the roadmap HTML was unchanged; roadmap closure later
ticked only `p2-lifecycle` and PR #8 was opened. Historical state before the squash
merge: `main` was at `1319b393ec54ae154c02a48e2d0f7cb67584063b`, PR #8 was open and
unmerged, and the `p2-lifecycle` checkbox was ticked on the branch only. Current state:
PR #8 is CLOSED and MERGED as squash merge commit
`a63a959f179d817fc841163f6f231aade03f5a2f`; at merge, `main` advanced from
`1319b393ec54ae154c02a48e2d0f7cb67584063b` to that squash merge commit (later commits
may advance `main` further); the `p2-lifecycle` checkbox is ticked on `main`; branch
`feature/p2-lifecycle-contract`
still exists and was not deleted (historical merged branch). Follow-up records: the second independent review of
`6c6261b41348638dee831c5aeac9ef30db34574e` accepted the cross-entity atomicity section and
the corrected state record, and required one timeout retry-classification correction in
the outcome table. That correction is committed and pushed on the same branch at
`0c40f93e9420ae09979a36b8bbb212873989d851` (parent
`6c6261b41348638dee831c5aeac9ef30db34574e`). The third independent architecture review
approved the architecture on 2026-12-22. Historical state at that point: architecture
approved, awaiting roadmap tick authorization; the roadmap checkbox, PR, and merge were
not yet done. Historical state before merge: `p2-lifecycle` was ticked on the branch and
PR #8 was open, not merged. Current state: PR #8 is CLOSED and MERGED as squash merge
commit `a63a959f179d817fc841163f6f231aade03f5a2f`; `p2-lifecycle` is approved, closed,
and merged, and its checkbox is ticked on `main`.

### p2-lifecycle closure evidence (2026-12-22)

- Task: `p2-lifecycle` — «طراحی State Machine و انتقال‌های مجاز وضعیت» (Phase 2,
  documentation only).
- Branch: `feature/p2-lifecycle-contract`, created from `main` at
  `1319b393ec54ae154c02a48e2d0f7cb67584063b`; pushed to
  `origin/feature/p2-lifecycle-contract`.
- Commits on the branch (oldest first):
  1. `4e143137853acfe77235b8fbc84613ef3ed15956` — `docs(domain): define lifecycle states and
     allowed transitions` (parent `1319b393ec54ae154c02a48e2d0f7cb67584063b`);
     `PROJECT_STATE.md` +76, `docs/architecture/domain-model.md` +380; 2 files changed,
     434 insertions(+), 22 deletions(-).
  2. `6c6261b41348638dee831c5aeac9ef30db34574e` — `docs(domain): define Task/Execution
     cross-entity atomicity and correct state record` (parent `4e143137...`);
     `PROJECT_STATE.md` +64, `docs/architecture/domain-model.md` +68; 2 files changed,
     109 insertions(+), 23 deletions(-).
  3. `0c40f93e9420ae09979a36b8bbb212873989d851` — `docs(domain): align timeout outcome with
     Task retry policy` (parent `6c6261b4...`); `PROJECT_STATE.md` +20,
     `docs/architecture/domain-model.md` +4/-2; 2 files changed, 19 insertions(+),
     5 deletions(-).
- Final reviewed architecture head: `0c40f93e9420ae09979a36b8bbb212873989d851`.
- Changed files through the reviewed architecture head `0c40f93e...`:
  `docs/architecture/domain-model.md` and `PROJECT_STATE.md` only. No code, test,
  workflow, dependency, roadmap, or other documentation file changed in that phase.
  The later authorized roadmap closure commit added `docs/roadmap/Agent_Roadmap.html` and
  changed exactly one checkbox (`p2-lifecycle`); no other roadmap content changed.
- Architecture review: approved by the independent architecture reviewer on 2026-12-22 at
  `0c40f93e9420ae09979a36b8bbb212873989d851`. The first review of `4e143137...` required
  cross-entity Task/Execution atomicity and state-record corrections; the second review of
  `6c6261b4...` required the timeout retry-classification correction; the third review
  accepted the result and confirmed the timeout contradiction is resolved.
- Deferred to later phases: persistence, transaction isolation, compare-and-set/locking
  mechanics, and state repair tooling (Phase 3); Schedule suppression and rescheduling
  details (Phase 4); cooperative cancellation, timeout and lease fencing, Worker heartbeats
  (Phase 5); human approval UX, audit storage, and isolation (Phases 6 and 11); Plugin
  verification-failure retention, update/upgrade lifecycle, and installation mechanics
  (Phase 11); Event and Message transport, retry, acknowledgement, dead-letter/replay, and
  storage. No executable tests cover the lifecycle contract.
- Roadmap closure and PR (2026-12-22, authorized): exactly one checkbox,
  `p2-lifecycle`, was changed to checked in `docs/roadmap/Agent_Roadmap.html`; no other
  checkbox, task, phase, ordering, or content changed. Roadmap after the tick: 131 tasks,
  35 checked, 96 remaining, Phase 0 12/12, Phase 1 16/16, Phase 2 7/9; SHA-256
  `1f0dbe645333a7846df7433ea8b5532dabb6044915cd238c204244f5349bbae5`. The changes were
  committed and pushed to `feature/p2-lifecycle-contract`, and a PR targeting `main` was
  created as PR #8 with the complete lifecycle mission scope. PR #8 is CLOSED and MERGED
  as squash merge commit `a63a959f179d817fc841163f6f231aade03f5a2f` (parent
  `1319b393ec54ae154c02a48e2d0f7cb67584063b`); `main` advanced to that commit (CI run
  50941438190, success), the `p2-lifecycle` checkbox is ticked on `main`, and the branch
  `feature/p2-lifecycle-contract` still exists (not deleted). No next roadmap task was
  started in this mission; `p2-adr` is authorized as the next mission but not completed.
- Sourcery review remediation on PR #8 (2026-12-22): eight review comments, all addressed
  in `docs/architecture/domain-model.md` and this file: creation-path validation and
  transient states; failure pairing conditional on no accepted cancellation; Schedule
  occurrence/Archive race; enabled-dependent block on Plugin disable/uninstall; suppressed
  occurrence precedence over run-once-on-recovery; Agent creation path in the lifecycle
  matrix; mission status reconciliation in this file; and the Plugin activation scope.
  Approved architecture decision (2026-12-22) for the last comment: Plugin lifecycle
  (`installed`, `enabled`, `disabled`, `uninstalled`) is global to the Plugin record; a
  globally enabled Plugin does not automatically expose all its capabilities to every
  Agent; each Agent's own `capabilities` configuration determines which Plugin
  capabilities are available to it; deactivating one Plugin capability for one Agent is an
  Agent configuration change that does not change the Plugin state or affect other Agents;
  disabling a Plugin globally removes its contributions from new invocations for every
  Agent; re-enabling a Plugin does not restore capabilities previously removed from
  individual Agent configurations; no per-association lifecycle state, association entity,
  or new Plugin state is introduced. Permission, approval, dependency, isolation, and
  non-cancellation rules are preserved, and capability configuration never grants
  permission. The decision is recorded in `docs/architecture/domain-model.md`; its commit
  SHA is recorded in the final report. Sourcery approved PR #8 and the PR is CLOSED and
  MERGED as squash merge commit `a63a959f179d817fc841163f6f231aade03f5a2f`.

Recorded for the Phase 1 merge (2026-12-21); PR #1 was merged into `main` with a merge
commit:

- Historical working branch (Phase 1): `feature/initial-bootstrap` (merged into `main`;
  branch not deleted)
- PR #1 head commit: `3adb2f47927744bad7c3ad17513004fdc2839871`
- PR #1 merge commit: `666cf597fa31955a73ec1b3f0dcfea491fc2b274`
- `main`: `666cf597fa31955a73ec1b3f0dcfea491fc2b274` (after the merge)
- Local HEAD on `main` (at the time of this update): `666cf597fa31955a73ec1b3f0dcfea491fc2b274`
- Working tree: clean
- Branch commit count: 19 commits on `feature/initial-bootstrap`; `main` contains those 19
  commits plus the merge commit.

Recent history on `main` (newest first, 20 commits):

- `666cf59` Merge pull request #1 from bagheri135/feature/initial-bootstrap
- `3adb2f4` Synchronize final commit SHA and branch state in project state
- `aeba571` Correct pytest result row in project state
- `9851abb` Synchronize project state with post-rebase validation results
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
updates it. The next commit (this update of the document) advances `main` past the merge
commit above; its SHA is available in the final report. The baseline recorded in this
section is `main` at the merge commit; the commit SHA of this update is recorded in the
final report. No earlier SHA in this section is presented as the current latest SHA after
that commit is pushed.

## 17. Pull Requests

- PR #1: https://github.com/bagheri135/Agent/pull/1
  - Verified with `gh pr view 1` on 2026-12-21: **MERGED** (taken out of Draft before the
    merge), base `main`, head `feature/initial-bootstrap`.
  - Head commit at merge: `3adb2f47927744bad7c3ad17513004fdc2839871`.
  - Merge method: merge commit. Merge commit: `666cf597fa31955a73ec1b3f0dcfea491fc2b274`
    at 2026-12-21T07:49:45Z.
  - CI run on the PR head commit: https://github.com/bagheri135/Agent/actions/runs/50709313556 (success).
  - CI run on `main` after the merge: https://github.com/bagheri135/Agent/actions/runs/50754550488 (success).
- PR #2: https://github.com/bagheri135/Agent/pull/2
  - Phase 2 Mission 2.1 (`p2-agent`), branch `feature/p2-agent-mission-2.1`, base `main`.
  - **MERGED** into `main` with a merge commit on 2026-12-21 after CI succeeded on the final
    PR head. Documentation only plus the approved roadmap checkbox `p2-agent` and this state
    record.
  - Reviewed and approved head: `eefa4bc392e336221911ef94a7d2409eaae30ffb` (approved by the
    technical lead and by Sourcery). Head commit at creation:
    `ac2290c3bb4e7ed673d4baad0369a912512e286e`.
  - The closure update (`p2-agent` checkbox and state record) was pushed to the same branch
    and PR as commit `2b004e59ab9987d4517936a2840caff56fa9ecd3` (CI run 50772686150, success).
  - Merged into `main` with merge commit `632eb52fe93d8c39718d3bb4916172ccb1ea150b` at
    2026-12-21T09:44:07Z. CI on `main` at the merge commit: run 50772867522 (success).
  - Final PR #2 scope against `main`: `PROJECT_STATE.md`,
    `docs/architecture/domain-model.md`, and `docs/roadmap/Agent_Roadmap.html` (only the
    `p2-agent` checkbox attribute changed in the roadmap).
- PR #3: https://github.com/bagheri135/Agent/pull/3
  - Phase 2 Mission `p2-task`, branch `feature/p2-task-contract`, base `main` at
    `59c7acc5b183640b57f64b5ea19d2c83d6791594`.
  - Verified with `gh pr view 3` on 2026-12-21: **MERGED** at 2026-12-21T10:39:40Z.
  - Reviewed and approved head: `7b6a81de328190c9211137d992ebfa2ba994d024`. Approval
    closure-preparation commit on the same branch: `fe65f928687caa342bd69b41c192a70a0e47d849`
    (CI on that PR head: run 50782004319, success).
  - Merge commit: `742bfc5eec8dd39ed60d9b2211ae961adf158e1f` (one parent,
    `59c7acc5b183640b57f64b5ea19d2c83d6791594`). CI on `main` at the merge commit: run
    50782386341 (success).
  - Scope: `docs/architecture/domain-model.md`, `PROJECT_STATE.md`, and the `p2-task`
    checkbox in `docs/roadmap/Agent_Roadmap.html`. Documentation only. No executable tests
    exist for the contract; no Sourcery review was recorded on this PR.
- PR #4: https://github.com/bagheri135/Agent/pull/4
  - Phase 2 Mission `p2-execution`, branch `feature/p2-execution-contract`, base `main` at
    `05a4765e6949dee5318f5d340320ea2ee93f65e7`.
  - Verified with `gh pr view 4` on 2026-12-21: **MERGED** (`state: MERGED`,
    `mergedAt: 2026-12-21T11:24:38Z`, `isDraft: false`), closed and no longer Draft.
    PR head at merge: `b1a8e9a143558e33e4ab30fe14b5d02f40dab65d`.
  - Merge commit: squash merge `d948bd9f3d0a761139bace2e388cd4b716e6449b` (single parent
    `05a4765e6949dee5318f5d340320ea2ee93f65e7`). CI run 50790000210 on the merge commit
    succeeded. Earlier PR head CI runs: 50787225979 on contract head `24ddb98...` and
    50789538102 on closure-prep head `b1a8e9a...`, both success.
  - Contract approved by the technical lead on 2026-12-21 after independent review of the
    actual PR #4 diff. The technical lead verified the closure-prep commit and tick and
    then merged PR #4.
  - Scope of PR #4: `docs/architecture/domain-model.md`, `PROJECT_STATE.md`, and the
    `p2-execution` checkbox in `docs/roadmap/Agent_Roadmap.html` (only the checkbox
    attribute changed). The `p2-execution` checkbox is checked on `main` after the merge.
  - Residual limitations: no executable tests cover the domain contract; no official
    Sourcery review was submitted (only a Sourcery bot issue comment with a reviewer guide
    and no inline comments); implementation remains deferred to later roadmap tasks.
- PR #5: https://github.com/bagheri135/Agent/pull/5
  - Phase 2 Mission `p2-worker`, branch `feature/p2-worker-contract`, base `main` at
    `0f7ae1d46367a4bdaf291e91714c7b36b7ea9c8a`.
  - Verified with `gh pr view 5` on 2026-12-21: **MERGED** (`state: MERGED`,
    `isDraft: false`, `mergedAt: 2026-12-21T21:07:03Z`), closed. PR head at merge:
    `06439bfd1c07e3123a09923a0d71483dd6e0c076`.
  - Merge commit: `7adc57670a180b0be305f86cda8302fa0731bf72` (single parent
    `0f7ae1d46367a4bdaf291e91714c7b36b7ea9c8a`). CI run 50899238006 on the merge commit
    succeeded. Earlier PR head CI runs: 50897073260 on `856cb09...` and the closure-prep
    head run recorded in the closure-prep final report, both success.
  - Technical content approved by ChatGPT on 2026-12-21 at head
    `856cb09ab3466f77299fc7c034fff5a22410d992` (CI run 50897073260, success).
  - Scope of PR #5: `docs/architecture/domain-model.md`, `PROJECT_STATE.md`, and the
    `p2-worker` checkbox in `docs/roadmap/Agent_Roadmap.html` (only the checkbox attribute
    changed). The `p2-worker` checkbox is checked on `main` after the merge.
  - Residual limitation: the Worker contract has no executable tests; implementation is
    deferred to later roadmap tasks.
- PR #6: https://github.com/bagheri135/Agent/pull/6
  - Phase 2 Mission `p2-events`, branch `feature/p2-events-contract`, base `main` at
    `14a6f502cb8c83ffabd167dbd7e583fbce8075b4`.
  - Verified with `gh pr view 6` on 2026-12-21: **MERGED** (`state: MERGED`,
    `isDraft: false`, `mergedAt: 2026-12-21T22:14:32Z`), closed. PR head at merge:
    `56d3fd6b84c47b6e2afbd120eef12c4de2734efc`.
  - Merge commit: squash merge `38e1e3f8cca51cae672866aae698f7ce9078f1ae` (single parent
    `14a6f502cb8c83ffabd167dbd7e583fbce8075b4`). CI run 50912037773 on the merge commit
    succeeded. Earlier PR head CI runs: 50909760523 on `7630cdb...` and 50911378465 on
    `56d3fd6...`, both success.
  - The `p2-events` checkbox is checked on `main` after the merge.
  - Contract commit: `2cb75c3d22367e07a16dbfa246c540b1bd0e73b0` (parent
    `14a6f502cb8c83ffabd167dbd7e583fbce8075b4`).
  - Scope: `docs/architecture/domain-model.md`,
    `docs/architecture/security-model.md`,
    `docs/architecture/data-retention-and-recovery.md`,
    `docs/decisions/0013-events-and-messages.md` (proposed), and `PROJECT_STATE.md`.
    Documentation only; no code, test, schema, broker, transport, queue, API, runtime, or
    roadmap change.
  - Residual limitation: the Event/Message contract has no executable tests; persistence,
    dispatch, permissions, audit, logging, and multi-agent behavior are deferred to later
    phases.
- PR #7: https://github.com/bagheri135/Agent/pull/7
  - Phase 2 Mission `p2-plugin-contract`, branch `feature/p2-plugin-contract`, base `main`
    at `c424a4377c2b5883f30f1957f76cf96b92e35d94`.
  - Verified with `gh pr view 7` on 2026-12-21: **MERGED** (`state: MERGED`,
    `isDraft: false`, `mergedAt: 2026-12-21T23:10:10Z`), closed. PR head at merge:
    `35d34471d10dd768274464cde99d0c26f0747a5a`.
  - Merge commit: squash merge `b2fca1fb3c36668e728b8f88056dbb9c89a4bc3b` (single parent
    `c424a4377c2b5883f30f1957f76cf96b92e35d94`). CI run 50922110944 on the merge commit
    succeeded. PR head CI runs: 50917433898 on `20e22a5...`, 50919893400 on `eca3e5b...`,
    and 50921504956 on `35d3447...`, all success.
  - The `p2-plugin-contract` checkbox is checked on `main` after the merge.
  - Scope: `docs/architecture/domain-model.md`, `docs/architecture/security-model.md`,
    `PROJECT_STATE.md`, and only the `p2-plugin-contract` checkbox in
    `docs/roadmap/Agent_Roadmap.html`. Documentation only; no code, test, schema, API,
    runtime, or infrastructure change.
  - Residual limitation: Plugin, Extension Point, and Permission concepts have no
    executable tests; manifest schema, permission catalog, enforcement, runtime, and
    isolation remain deferred to Phases 6 and 11.

## 18. Architecture Decision Records

All ADRs are in `docs/decisions/`. ADR 0001 is unchanged. ADRs 0002-0012 were added in Phase 0
and were approved by the user as Phase 0 work item 4. ADR 0013 is proposed by the
p2-events mission and remains marked Proposed in its own file (not changed by this
reconciliation).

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
| 0013 | Event Records and Messages as Separate Concepts | Proposed (review pending; transport and storage deferred) |

Deferred technical selections: sandbox technology, extension contract format and version
scheme, exact storage schema, scheduler library final choice, backup archive format.

## 19. Known Issues and Risks

- PR #1 is merged into `main` (merge commit `666cf597...`); Phase 1 is formally closed at
  16/16.
- `p1-security-setting` is implemented, independently approved, and checked in the
  repository roadmap.
- `p1-merge` is complete: the user approved the merge, PR #1 was merged into `main`, and
  the checkbox is checked in the repository roadmap.
- Phase 0 is closed. Phase 2 remains active. `p2-agent` and `p2-task` are
  approved and closed as missions; Phase 2 itself is not closed. PR #3
  (`p2-task`) is merged into `main` as
  `742bfc5eec8dd39ed60d9b2211ae961adf158e1f`. Mission `p2-adr` —
  «ثبت مدل دامنه و تصمیمات در مستندات و ADR» — is approved, completed,
  and merged into `main` by PR #11 (squash merge commit
  `44f803a2ad1b975fe62bbcef5a8ec6d726732e1d`); its roadmap checkbox is
  checked on `main`. The p2-adr checklist evidence (13-ADR audit accepted,
  domain-model review accepted, ADR 0013 stays Proposed, I-1 false positive,
  I-2 and I-3 not blockers, no architectural correction and no new ADR) is
  recorded in section 11. The next mission, `p2-review`, has not started
  and is not authorized without a separate technical-lead decision.
- Repository security settings other than Private Vulnerability Reporting are unchanged;
  Dependabot security updates, non-provider secret scanning patterns, and secret scanning
  validity checks remain disabled. These are not part of approved scope in this mission.
- Acceptance criteria for Phases 2-14 are requirements that no test has verified yet; several
  numeric targets (timing tolerances, timeouts, guardrails, scalability metrics) are not set
  by the roadmap and must be recorded before the related tests are written.
- Phase 2 Mission `p2-lifecycle` residual risk: the lifecycle contract is documentation
  only with no executable tests. Atomic compare-and-set and persistence mechanics,
  Schedule suppression/rescheduling details, cooperative cancellation and timeout/lease
  fencing, Plugin update and verification-failure retention, Event delivery mechanics, and
  repair tooling for an unknown stored state are deferred to later phases. The
  architecture was approved on 2026-12-22; PR #8 was merged as squash merge commit
  `a63a959f179d817fc841163f6f231aade03f5a2f`, and the `p2-lifecycle` checkbox is ticked on
  `main`. No unresolved contradiction
  blocks the design; rescheduling rules and Plugin failed-discovery/update behavior remain
  open/deferred, and no automatic state repair is permitted before an approved process
  exists.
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
- Documentation history: the Phase 0 acceptance criteria and this file keep historical
  statements from earlier stages. Where a statement describes an earlier repository state,
  a dated clarification marks it as historical. Residual risk: older commits in Git history
  still contain the old wording; Git history was not rewritten.
- Phase 2 Mission 2.1 (`p2-agent`) is approved and closed; PR #2 was merged into `main` and
  the roadmap checkbox `p2-agent` is checked. Mission `p2-task` — «تعریف Task، ورودی،
  خروجی، اولویت و سیاست تکرار» — is approved and closed as a mission; its roadmap checkbox
  `p2-task` is checked on `main`, and PR #3 is merged into `main` as commit
  `742bfc5eec8dd39ed60d9b2211ae961adf158e1f`. Mission `p2-execution` — «تعریف
  Execution، نتیجه، لاگ، خطا و زمان‌بندی اجرا» — is approved, closed, and merged through
  PR #4 (squash merge `d948bd9f3d0a761139bace2e388cd4b716e6449b`). Mission `p2-worker` —
  «تعریف Worker، ظرفیت، سلامت و چرخه عمر» — is approved, closed, and merged through PR #5
  as merge commit `7adc57670a180b0be305f86cda8302fa0731bf72` (CI run 50899238006, success).
  Mission `p2-events` — «تعریف Event، پیام‌ها و ارتباط میان اجزا» — is approved, closed,
  and merged through PR #6 (squash merge commit
  `38e1e3f8cca51cae672866aae698f7ce9078f1ae`; CI run 50912037773, success). Phase 2 is in
  progress at 8 of 9 tasks checked in the repository roadmap; `p2-plugin-contract` is
  approved, closed, and merged through PR #7 (squash merge commit
  `b2fca1fb3c36668e728b8f88056dbb9c89a4bc3b`; CI run 50922110944, success); `p2-lifecycle`
  is approved, closed, and merged through PR #8 (squash merge commit
  `a63a959f179d817fc841163f6f231aade03f5a2f`; CI run 50941438190, success); Phase 2 itself
  is not closed. Mission `p2-adr` is approved, completed, and merged through
  PR #11 (squash merge commit
  `44f803a2ad1b975fe62bbcef5a8ec6d726732e1d`); its roadmap checkbox is
  checked on `main`. The next step is `p2-review`, which has not started
  and requires separate technical-lead authorization.
- Lifecycle semantics approved with `p2-agent` (recorded in the domain model after the
  independent review remediation): Disable blocks new work only; Stop does the same and requests
  cooperative cancellation of running or waiting attempts, without promising an instant
  stop; both end in `disabled` and there is no `stopped` state; Archive is allowed only from
  `disabled` when all owned Tasks are final and all Schedules are non-active; `created` is a
  transient state that is never stored. The Phase 3 roadmap item names enable, stop, disable,
  and archive, so the Phase 3 lifecycle implementation must follow these rules.
- Task contract decisions approved with `p2-task` on 2026-12-21 (documentation only; PR #3
  merged as `742bfc5eec8dd39ed60d9b2211ae961adf158e1f`): priority domain `1` to
  `5` with platform default `3`; `max_attempts` range `1` to `10` with platform default
  `3`; deterministic exponential retry delay with no jitter (base `1` to `600` s, platform
  default `30` s; cap at least the base and at most `86400` s, platform default `600` s;
  invalid base/cap combinations rejected atomically); Task input limit 256 KiB and output
  limit 1 MiB; input immutable from `queued`; Task creation and `queued -> running` both
  require the Agent to be currently `enabled`; retry policy immutable from creation; a Task
  may have zero or more Execution attempts. These choices are approved with the contract;
  they have no executable implementation or tests yet.
- Dependencies after `p2-task`: the permission concepts, attribution, and no-self-grant
  rules inside agent configuration are defined by `p2-plugin-contract`; the full grant
  schema, validation, and enforcement are deferred to Phase 6 and Phase 11; the Task timeout default and Execution result, error,
  and timing domain definitions are assigned to `p2-execution`; the Task type catalog and
  executable input/output schema validation implementation are assigned to `p5-runtime`;
  Task input, output, result, and run-time storage to `p5-results`; the error catalog and
  retryability classification to `p5-retry`. The term `max_attempts` (total attempts
  including the first) is fixed and both contracts use it.
- Implementation boundaries deferred with this contract: Phase 3 (transaction, uniqueness,
  compare-and-set, archive precondition mechanisms), Phase 4 (Schedule suppression
  mechanism), Phase 5 (dispatch fencing and cooperative cancellation), Phase 6 (approval
  workflow and audit storage), Phase 13 (revision high-water mark on restore).
- Residual risk: the Agent lifecycle and Task contract guarantees are documentation only.
  They have no executable tests yet. They stay untested until Phase 3 and
  later phases implement them and add tests.
- No Sourcery review was recorded on PR #3; the approval rests on the technical lead's
  independent review. Limitation kept: the documentation contract still has no executable
  tests.
- Merge state: PR #3 is merged into `main` as commit
  `742bfc5eec8dd39ed60d9b2211ae961adf158e1f`; the `p2-task` contract and its checked roadmap
  checkbox are on `main` after the merge.
- Mission `p2-execution`: the technical lead approved the Execution contract after
  independent review and merged PR #4 as squash merge commit
  `d948bd9f3d0a761139bace2e388cd4b716e6449b` at 2026-12-21T11:24:38Z. The
  `p2-execution` checkbox is checked on `main`; the mission is closed. No later Phase 2
  task is authorized until the technical lead issues the next mission.
- Approved Execution contract decisions: `expired` is not a state (lease expiry leads
  to final `failed` with `lease_expired`); `timeout_seconds` range `1` to `86400`, platform
  default `300`, Agent key `task_defaults.timeout_seconds`, Task value snapshotted at
  creation, deadline `started_at + timeout_seconds`; timeout ends the attempt as `failed`
  with error kind `timeout`; grace period bounded to at most `300` s with its exact setting
  deferred to `p5-timeout`; Execution result stored only after output validation and only
  as a Task output through the atomic Task `running -> succeeded` commit.
- Residual risks kept: no executable tests exist for any domain contract yet; no official
  Sourcery review of PR #4 was submitted; no implementation exists for Execution, timeout,
  cancellation, logs, error records, or redaction; implementation and enforcement remain
  deferred to later roadmap tasks (`p5-runtime`, `p5-timeout`, `p5-workers`, `p5-retry`,
  `p5-results`, `p5-crash`, Phase 3 persistence); error catalog and retryability
  classification remain owned by `p5-retry`.
- Mission `p2-worker` (approved, closed, and merged through PR #5 as merge commit
  `7adc57670a180b0be305f86cda8302fa0731bf72`; CI run 50899238006, success): technical
  content approved at head `856cb09ab3466f77299fc7c034fff5a22410d992` (CI run 50897073260,
  success). A limited architecture clarification on 2026-12-21 resolves two review
  ambiguities.
  Worker liveness is independent of any single Execution lease expiry (a lost Worker is
  detected only from the Worker heartbeat deadline; one expired Execution lease makes only
  that Execution final `failed` with `lease_expired`). `heartbeat_interval` and
  `lease_duration` are separate parameters (`lease_duration >= 2 * heartbeat_interval`),
  and the accepted Worker heartbeat is the only lease renewal mechanism. A temporal
  clarification on 2026-12-21 corrects the claim that a lost Worker's leases are always
  already expired: each lease is ended only by its own `lease_expires_at` or an earlier
  final state, a lease can still be valid after the Worker is `lost`, and the lost Worker
  cannot renew or finalize it. These rules remain documentation only and have no
  executable tests.
- Mission `p2-events` (approved, closed, and merged through PR #6 as squash merge commit
  `38e1e3f8cca51cae672866aae698f7ce9078f1ae`; CI run 50912037773, success):
  documentation-only Event/Message contract on branch
  `feature/p2-events-contract`, baseline `main` at
  `14a6f502cb8c83ffabd167dbd7e583fbce8075b4` (CI run 50900906757, success). Changed files:
  `docs/architecture/domain-model.md`, `docs/architecture/security-model.md`,
  `docs/architecture/data-retention-and-recovery.md`,
  `docs/decisions/0013-events-and-messages.md` (proposed), and `PROJECT_STATE.md`.
  Open decisions kept deferred to avoid premature lock-in: broker/transport/queue choice,
  delivery guarantee level per transport, retry counts and backoff, acknowledgement timeout,
  dead-letter/replay tooling, delivery cursor storage, ordering keys or stream sequences,
  event type catalog format, schema registry technology, message retention durations, and
  `causation_id` reference validation and retention (future transport and storage design).
  Documentation consistency corrections on 2026-12-21: metadata limits and validation
  apply only to Event metadata and Message defines no metadata field; Message
  `correlation_id` and `causation_id` are separate trace fields; referenced Messages are
  not required to be stored or retrievable.
  Residual risk: all Event and Message rules are documentation only with no executable
  tests; atomic Event recording and delivery mechanics are deferred to Phase 3/4/6/8/10;
  no exactly-once delivery, global ordering, or durable delivery is promised.

## 20. Deferred Ideas

Recorded only as deferred items; they are not approved scope and add no phases:

- Sandbox technology selection (Docker, WASM, OS-level mechanisms, or others) after a
  documented cross-platform technical assessment.
- Plugin signing and integrity verification mechanisms.
- Encrypted secret export format for cross-machine recovery.
- PostgreSQL migration tooling details.

## 21. Approved Next Step

- Phase 3 mission `p3-db-design` — «طراحی Schema و روابط دیتابیس» — is technically approved, merged, and closed on 2026-12-22 through PR #18, squash merge commit `0a2f078b0d7f8a72df98100c4be1871532a7bfdc`. The roadmap checkbox is checked after post-merge validation.
- Post-merge validation on exact main SHA `0a2f078b0d7f8a72df98100c4be1871532a7bfdc` passed: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest` (1 passed), and `uv build`. Freebuff reported clean working tree before/after and no mismatches.
- Phase 3 `p3-sqlalchemy` — «پیاده‌سازی لایه SQLAlchemy و مدیریت Session» — was completed and merged through PR #19; see section 25. The next task `p3-alembic` is implemented in PR #20 and is undergoing final independent validation; it is not accepted or merged yet.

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


## 23. Phase 2 `p2-review` — Technical Review and Acceptance Record (2026-12-22)

- Review baseline: `d97037ca898e84e03b1ea0ee6fbfabb5a2cb2d12` (`main` before this closure-preparation PR).
- Technical-lead decision: **PASS WITH NON-BLOCKING FINDINGS**. The Phase 2 architecture
  review is accepted; no blocking contradiction, missing required domain contract, or
  roadmap scope violation was identified in the reviewed documentation.
- Acceptance evidence: the domain model and state machine were reviewed against the
  Phase 2 acceptance criteria; the domain entities, fields, states, invariants, and
  ownership were found consistent; all allowed transitions and forbidden transitions
  are specified; sequential ADRs 0001–0013 are present; the review remained conceptual
  and documentation-only, without introducing runtime, database, API, or implementation
  scope. The five CI-equivalent checks on the reviewed baseline passed:
  `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`,
  `uv run pytest` (1 passed), and `uv build`. GitHub Actions run 50992878909 for
  baseline `d97037ca898e84e03b1ea0ee6fbfabb5a2cb2d12` completed successfully:
  https://github.com/bagheri135/Agent/actions/runs/50992878909
- Non-blocking finding F-01 (historical completeness): ADR 0003 records the original
  six core concepts; Event and Message were introduced later in ADR 0013 and the domain
  model. This is not a contradiction in the current model and does not require a
  retroactive ADR 0003 edit.
- ADR 0013 (`docs/decisions/0013-events-and-messages.md`) remains **Proposed**
  (review pending; transport and storage deferred). Its inclusion in the domain model
  does not imply acceptance of the ADR or implementation of transport/storage.
- Review limitations: this was an architecture/documentation review, not runtime or
  database verification. The data-retention document was not re-read line-by-line during
  the final supplementary pass; no finding from that limited inspection was treated as
  proof of runtime behavior.
- Roadmap closure synchronization: only the existing `p2-review` checkbox in
  `docs/roadmap/Agent_Roadmap.html` is checked in this PR. Expected count after merge:
  131 total, 37 checked, 94 remaining; Phase 2 9/9. This PR does not authorize Phase 3.
- Status: review decision approved; formal Phase 2 closure on `main` is pending this
  PR's independent diff review and merge. The next roadmap task remains unauthorized.


## 24. Phase 3 `p3-db-design` — Schema Design Acceptance and Post-Merge Validation (2026-12-22)

- Mission: «طراحی Schema و روابط دیتابیس» (`p3-db-design`), documentation-only database schema proposal.
- PR #18: https://github.com/bagheri135/Agent/pull/18; squash-merged into `main` as `0a2f078b0d7f8a72df98100c4be1871532a7bfdc`.
- Accepted artifact: `docs/architecture/database-schema.md`; schema/domain consistency independently reviewed against domain model, security model, retention/recovery, and ADR 0013. It defines durable Schedule occurrence uniqueness and ownership integrity, configuration version/revision source of truth, lifecycle alignment, Execution lease model, Worker liveness distinction, Plugin states, and required Event persistence while keeping Message transport/delivery deferred. No runtime, ORM, migration, or database engine implementation is claimed.
- Post-merge validation by Freebuff at exact SHA `0a2f078b0d7f8a72df98100c4be1871532a7bfdc`: fetch and fast-forward succeeded; `main` and `origin/main` matched the target SHA; working tree clean before and after; only `docs/architecture/database-schema.md` was in the merge commit. All five commands passed: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest` (1 passed), and `uv build`. No errors or mismatches reported.
- Roadmap synchronized by ChatGPT: only existing task `p3-db-design` checkbox checked; 131 tasks total, 38 checked, 93 unchecked; Phase 3 now 1/8. Roadmap SHA-256 after this checkbox update is pending local computation/verification.
- Next task, strictly in roadmap order: `p3-sqlalchemy` — «پیاده‌سازی لایه SQLAlchemy و مدیریت Session». Not started; requires its own mission scope and acceptance criteria.


## 25. Phase 3 `p3-sqlalchemy` — SQLAlchemy Session Layer Acceptance and Validation (2026-12-22)

- Mission: `p3-sqlalchemy` — «پیاده‌سازی لایه SQLAlchemy و مدیریت Session»; scoped to SQLAlchemy dependency, configured Engine/sessionmaker, transaction-scoped Session commit/rollback/close, Engine disposal, SQLite-focused tests, and architecture documentation. No Alembic/migrations, domain ORM entities, Registry/CRUD, Agent persistence, lifecycle behavior, PostgreSQL validation, or API endpoints were added.
- PR #19: https://github.com/bagheri135/Agent/pull/19; branch `feature/p3-sqlalchemy-session`; validated final head `9d70d618d251bce67c929b026400a1310a9c207b`. The initial validation identified one SQLite pool-test portability issue; ChatGPT corrected only that test, and the second validation passed.
- Independent technical review of the final PR head confirmed the Database implementation, settings, lockfile, focused tests, and scope-limited documentation align with the approved task. The corrected disposal test checks that Engine disposal replaces the pool instance rather than calling a pool-specific unsupported method.
- Freebuff validated exact SHA `9d70d618d251bce67c929b026400a1310a9c207b`: `uv sync --locked` PASS; `uv run ruff check .` PASS; `uv run ruff format --check .` PASS (35 files); `uv run pytest` PASS (6 passed); `uv build` PASS (sdist and wheel). HEAD matched 1/1; working tree clean before and after; no errors or mismatches.
- User authorized merge after validation. PR #19 squash-merged into `main` as commit `3b890e7af8e17493c25af663749a509c501613a5`.
- Roadmap checkbox `p3-sqlalchemy` was checked by ChatGPT after review and validation; roadmap update commit `e8d8b2980f71c22dc87d6a707e49f0eac23b3d74`. Current expected roadmap progress: 131 tasks total, 39 checked, 92 unchecked; Phase 3 2/8.
- Missions `p3-alembic` and `p3-registry` are accepted and closed; see sections 27 and 30. The next task in official roadmap order is Phase 3 `p3-config` — «ذخیره و اعتبارسنجی تنظیمات مستقل هر ایجنت». It is authorized as the sole next mission; no later task is authorized.


## 26. Phase 3 `p3-alembic` — Migration Infrastructure Implementation and Validation (2026-12-22)

- Mission: `p3-alembic` — versioned Alembic migration infrastructure only. Scope is Alembic runtime dependency and lock, root configuration, application-settings-driven migration environment, reusable revision template, empty root baseline revision, SQLite migration tests, and supporting documentation. No domain ORM metadata/tables, autogeneration, CRUD, Agent persistence, lifecycle behavior, PostgreSQL validation, or API endpoints are included.
- PR #20: https://github.com/bagheri135/Agent/pull/20; original implementation head `89f79a63ad89a903df4d4e7a4b87501c6d692b0f`. The PR branch was based on an earlier main and its state/README had become stale after PR #19. The synchronization commit retains both the PR head and current main as parents, preserving the existing SQLAlchemy work and its history.
- Final review correction: Alembic now treats the resolved Agent setting `AGENT_DATABASE_URL` (via `get_settings().database_url`) as authoritative even when it equals the default SQLite URL. An explicit `config.attributes["database_url"]` override remains available for programmatic/test use. The previous heuristic that treated a default-valued setting as absent and fell back to `alembic.ini` has been removed.
- Validation evidence for the pre-correction PR head `89f79a63ad89a903df4d4e7a4b87501c6d692b0f`: Freebuff reported `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest` (11 passed), and `uv build` all passed; working tree clean before and after. This evidence does not validate the final correction/synchronization commit; a fresh exact-SHA validation is required.
- Roadmap status: `p3-alembic` remains unchecked until final review and exact-SHA validation are accepted. Current main baseline before synchronization had 39 of 131 tasks checked, including `p3-sqlalchemy`; expected count after later acceptance and checkbox update is 40 of 131, not 41.
- Remaining gate: Freebuff must pull and validate the exact synchronization SHA; technical acceptance and PR merge decision follow only after that report. No next task is authorized before closure.


## 27. Phase 3 `p3-alembic` — Technical Acceptance, Merge, and Closure (2026-12-22)

- Final PR: #20, `https://github.com/bagheri135/Agent/pull/20`, branch
  `feature/p3-alembic-migrations`, exact validated head
  `2b61833cf2b44ae6ba0fce8b2b0af99f8525eadd`.
- Independent GitHub inspection confirmed PR #20 was open, non-draft, mergeable, targeted
  `main`, and its head SHA exactly matched the eighth Freebuff validation report. The
  reviewed diff remained within the approved Alembic-only scope: runtime dependency and lock,
  root configuration, settings-driven online/offline migration environment, reusable
  revision template, empty baseline revision, SQLite tests, and migration documentation.
- Technical review accepted the explicit precedence of `config.attributes["database_url"]`
  for programmatic use and otherwise the resolved Agent `database_url` setting as the
  authoritative source, including its default SQLite value. The baseline intentionally
  creates no domain tables; `target_metadata` remains `None`. No Registry, ORM entities,
  domain schema, PostgreSQL claim, API, or lifecycle behavior was introduced.
- Freebuff's eighth exact-SHA validation report: `uv sync --locked` PASS;
  `uv run ruff check .` PASS; `uv run ruff format --check .` PASS (39 files);
  `uv run pytest` PASS (12 passed); `uv build` PASS (sdist and wheel). Git fetch and
  checkout succeeded, HEAD equaled the target SHA, and the working tree was clean before
  and after. GitHub's combined commit-status endpoint returned no status entries; the
  recorded green evidence is the exact-SHA local validation report above.
- With the user's explicit merge instruction, PR #20 was squash-merged into `main` on
  2026-12-22 as `fcbe406ecc7244c85d155293745965344dc874e4`.
- ChatGPT synchronized only the existing `p3-alembic` checkbox in
  `docs/roadmap/Agent_Roadmap.html` on `main`; roadmap update commit:
  `392242a0f19161986ee9235caac71a8c9c3cef7d`. The authoritative HTML now contains
  40 checked tasks of 131 (91 unchecked); Phase 3 is 3/8. No task, label, identifier,
  description, ordering, or phase scope was changed.
- `README.md`, migration documentation, and this state record now reflect the merged
  Alembic implementation. The previous section 26 statements about awaiting validation and
  merge are historical pre-acceptance records; this section is the final closure record.
- Mission `p3-alembic` is **accepted, merged, roadmap-closed, and complete**. No PostgreSQL
  compatibility, domain ORM schema, or Registry behavior is implied by this acceptance.
- Authorized next mission: Phase 3 `p3-registry` — «ساخت Agent Registry و عملیات CRUD»,
  as scoped below. No later roadmap task is authorized.

## 28. Authorized Mission — Phase 3 `p3-registry` (2026-12-22)

**Objective:** implement the Agent Registry operations specified by the existing roadmap and
Phase 3 acceptance criteria, using the merged SQLAlchemy session layer and Alembic
infrastructure, while preserving the normative Agent identity and persistence invariants.

**Scope is strictly limited to the existing roadmap item `p3-registry`:**
- Implement Registry create, retrieve, list, and update operations for Agent definitions.
  Do not implement physical delete: the normative domain contract explicitly prohibits hard
  deletion, and Archive belongs to the separate `p3-lifecycle` roadmap task. Record this
  limitation rather than inventing delete semantics.
- Persist Agent identity and metadata required by the accepted domain model and
  `docs/architecture/database-schema.md`: stable opaque UUID v4 identifiers, trimmed
  human-readable names, NFC + case-folded + trimmed `name_key`, descriptions, stored status,
  and UTC timestamps.
- Store only `disabled`, `enabled`, or `archived` as persisted Agent statuses; successful
  registration transitions transient `created` directly to `disabled`. Do not expose
  enable/disable/stop/archive transitions in this mission.
- Enforce normalized name uniqueness atomically among non-archived Agents. Concurrent
  conflicting writes must not both succeed. Archived names may be reused by a new Agent with
  a new UUID; no identifier is ever reused.
- **Required initial configuration invariant:** the normative domain model and database
  schema require exactly one configuration for every stored Agent, and registration must
  create both records in one transaction. Therefore this Registry task must create the
  documented schema-version-1 default configuration row atomically with each Agent:
  `schema_version=1`, `revision=1`, `execution_mode="deterministic"`,
  `capabilities=[]`, `permissions=[]`, and `task_defaults={}`; `config_document`
  stores only the payload, not the schema_version/revision envelope. This is limited to
  provisioning the valid default record needed by registration and does not implement the
  `p3-config` task's configuration read/update API, general validation framework, revision
  compare-and-set, or permission-grant validation.
- Use the existing `Database` / `session_scope` infrastructure; do not create a second
  Engine/session lifecycle or bypass transaction management.
- Add the first approved domain-table Alembic revision(s) needed for Agent and its mandatory
  one-to-one default configuration. Keep the empty baseline revision immutable. Fresh
  database upgrade and downgrade must work, and migration ordering must be linear and
  reversible.
- Add focused automated tests against a real temporary SQLite database file for Registry
  create/read/list/update behavior, default-config atomic provisioning, uniqueness conflicts
  (including archived-name reuse), transaction rollback, invalid inputs, and constraints.
- Update only directly affected implementation documentation and `PROJECT_STATE.md`.
  Maintain the local-first default and avoid undocumented SQLite-only SQL; use portable
  SQLAlchemy constructs and database constraints.

**Explicit exclusions:**
- Configuration update/read API, general configuration validation, schema upgrades, revision
  compare-and-set, and permission grant validation (`p3-config`).
- Agent enable/stop/disable/archive operations (`p3-lifecycle`).
- Phase-wide integration test suite (`p3-tests`).
- PostgreSQL compatibility validation and path documentation (`p3-postgres`).
- Schedule, Task, Execution, Worker, Plugin, Event, or Message persistence.
- API endpoints, authentication/authorization, scheduler/runtime, UI, or any unlisted
  roadmap feature.
- No changes to roadmap checkbox states during implementation. The `p3-registry`
  checkbox remains unchecked until independent review, exact-SHA validation, and explicit
  acceptance.

**Architecture gates:**
- Read and follow `docs/architecture/domain-model.md`,
  `docs/architecture/database-schema.md`, and the Phase 3 section of
  `docs/architecture/phase-acceptance-criteria.md`.
- Preserve immutable UUID identity, Agent name validation and normalized uniqueness rules,
  and the `created`-is-transient rule. Never persist `created` as a stored status.
- Enforce `archived_at` iff status is `archived`; archived records are read-only.
- Do not invent lifecycle transitions. Registry update must not silently enable, disable,
  stop, or archive an Agent. Do not physically delete Agents or cascade-delete owned records.
- Every stored Agent must have exactly one configuration from the instant registration
  commits. Agent and default configuration creation must roll back together on any failure.
- No secrets, credentials, or real user data in tests, fixtures, logs, or documentation.

**Required implementation report:** changed files; design decisions and any unresolved
contract gaps; migration/revision details; exact test commands and outputs; Ruff/format/build
results; exact branch HEAD; clean working-tree evidence; and explicit confirmation that
excluded roadmap tasks and roadmap checkboxes were untouched.

**Workflow and role boundary:** ChatGPT is the sole implementation executor and technical owner: it changes code and documentation, creates branches and commits, opens PRs, performs independent review, and after acceptance merges and synchronizes the roadmap. Freebuff is validation-only: it may pull the exact requested SHA, execute only the five explicitly authorized commands, and return the raw report. Freebuff must not edit files, commit, push, create branches or PRs, merge, or tick roadmap items. The task is not complete until review, exact-SHA validation, merge, roadmap synchronization, and this state record are all closed.


## 29. Phase 3 `p3-registry` — Implementation Submitted for Exact-SHA Validation (2026-12-22)

- Implementation branch: `feature/p3-agent-registry`, created directly from the verified
  `main` baseline `f837bed3fd1923294732d11f8f2c6e1271c0a5ef`.
- Pull request: #21, `https://github.com/bagheri135/Agent/pull/21`. The PR is intentionally
  unmerged and the `p3-registry` roadmap checkbox remains unchecked pending independent
  review and exact-SHA validation.
- ChatGPT is the sole implementation executor and Git owner. Freebuff has no implementation,
  editing, commit, push, branch, PR, merge, or roadmap permissions. Freebuff's only authorized
  validation work is pulling the exact SHA specified by ChatGPT, running the five listed
  commands, and returning their unmodified outputs.
- Added SQLAlchemy mappings for `agents` and `agent_configs`, a UTC-aware timestamp type,
  and Registry operations for registration, retrieval, listing, and metadata updates.
  Registration writes a disabled Agent and its required schema-version-1 default configuration
  in one `Database.session_scope()` transaction. Physical deletion and lifecycle transitions
  are deliberately absent.
- Normalized names use NFC, trimming, and case-folding. A partial unique index enforces
  uniqueness among non-archived Agents; archived names may be reused with a new UUID.
  The migration adds checks for stored statuses, archived timestamp consistency, metadata
  lengths, configuration envelope values, and matching Agent/config identity.
- Added revision `0002_agent_registry`; the `0001_initial_schema_baseline` file remains
  unchanged. A deferred circular FK pair requires both Agent and configuration rows to exist
  at transaction commit. SQLite connections now explicitly enable FK enforcement. The
  migration uses dialect-specific table-creation ordering so PostgreSQL can add its second FK
  after both tables exist; this is not a PostgreSQL compatibility acceptance, which remains
  `p3-postgres`.
- Added focused Registry tests for default configuration provisioning, create/read/update/list,
  Unicode name conflicts and archived-name reuse, transaction rollback, invalid metadata,
  archived read-only behavior, and unknown identifiers. Migration tests now verify the
  Registry schema upgrade/downgrade cycle. Existing database session tests cover SQLite FK
  enforcement.
- Updated `README.md`, `docs/architecture/database-schema.md`,
  `docs/architecture/alembic-migrations.md`, `docs/architecture/sqlalchemy-session.md`,
  and added `docs/architecture/agent-registry.md`.
- No roadmap checkbox was changed. The approved roadmap remains 40/131 overall and Phase 3
  remains 3/8. The next tasks `p3-config`, `p3-lifecycle`, `p3-tests`, and
  `p3-postgres` remain excluded from this PR.
- Validation status: **not yet validated by Freebuff**. Do not mark this mission accepted
  until ChatGPT independently reviews the exact PR diff and Freebuff reports all five
  commands against the exact PR head SHA.


## 30. Phase 3 `p3-registry` — Technical Acceptance, Merge, Roadmap Synchronization, and Closure (2026-12-22)

- Mission: `p3-registry` — «ساخت Agent Registry و عملیات CRUD».
- PR #21: https://github.com/bagheri135/Agent/pull/21; branch
  `feature/p3-agent-registry`; exact validated head
  `3e81fd4bdedbcfc1718c9a350695600ec21a524b`.
- Independent review accepted the exact PR diff as within the authorized mission. It adds
  persistent Agent and AgentConfig mappings, atomic registration with the required default
  configuration, normalized active-name uniqueness, Registry create/read/list/update,
  migration revision `0002_agent_registry`, SQLite foreign-key enforcement, focused tests,
  and directly affected documentation. No lifecycle transitions, configuration mutation API,
  phase-wide integration suite, PostgreSQL acceptance, or other roadmap features were added.
- Freebuff's exact-SHA validation report matched the PR head and reported a clean working tree
  before and after. All five authorized commands passed: `uv sync --locked`,
  `uv run ruff check .` (All checks passed), `uv run ruff format --check .`
  (44 files already formatted), `uv run pytest` (24 passed, 0 failed), and
  `uv build` (sdist and wheel). All command exit codes were 0; no errors were reported.
- GitHub combined-status endpoint returned no status entries for the validated head; the
  recorded acceptance evidence is the exact-SHA Freebuff report above.
- With the user's explicit merge instruction, PR #21 was squash-merged into `main`.
  Merge commit: `71d3427efaa84e3776d93d56705ee05b134fdd52`.
- ChatGPT checked only the existing `p3-registry` checkbox in
  `docs/roadmap/Agent_Roadmap.html` after merge and validation. Roadmap update commit:
  `7281d18474f6766119bee533de07b11b769a04f2`. Progress is now 41/131 tasks overall;
  Phase 3 is 4/8. No task, identifier, description, ordering, phase, or scope was changed.
- The registry implementation and its default configuration provisioning are accepted on
  `main`. The separate `p3-config` mission remains responsible for configuration retrieval
  and mutation APIs, schema/document validation, revision concurrency control, and permission
  grant validation.
- Mission `p3-registry` is **accepted, merged, roadmap-closed, and complete**.
- Authorized next mission, strictly in roadmap order: Phase 3 `p3-config` —
  «ذخیره و اعتبارسنجی تنظیمات مستقل هر ایجنت». No later roadmap task is authorized.


## 31. Phase 3 `p3-config` — Implementation Submitted for Exact-SHA Validation (2026-12-22)

- Mission: `p3-config` — «ذخیره و اعتبارسنجی تنظیمات مستقل هر ایجنت», the next task in the
  official Phase 3 roadmap after accepted `p3-registry`.
- PR #22: https://github.com/bagheri135/Agent/pull/22; branch
  `feature/p3-agent-config`; latest implementation/test correction commit before this state refresh:
  `0cd3350234b0e07fbfad11fe901261d50deac52f`. The branch is based on `main` at
  `0095263ede62cf4fd9a0cf9ea36f4fbc982b26b3`. This state refresh becomes the final
  branch commit; the exact resulting validation SHA is issued separately.
- Added `src/agent/configuration.py` with `AgentConfigurationService` read and complete-document
  update operations, structured validation issues, and explicit stale-revision and archived
  configuration errors. Reads do not change revision or timestamps.
- Schema-version-1 validation applies to the whole payload: execution mode, optional model
  provider selection, unique capability identifiers, and Task defaults (`priority`,
  `max_attempts`, `timeout_seconds`). Unknown keys, nulls, invalid types/ranges, duplicate
  capabilities, and unsupported values are rejected with field paths and stable rule IDs;
  rejected values are not echoed. Missing optional keys receive explicit defaults on write.
- The persisted `schema_version` and `revision` remain in the authoritative database columns,
  outside `config_document`. Every accepted write requires `expected_revision`, compares it
  atomically, replaces the complete payload, increments revision exactly once, and updates
  the Agent and AgentConfig timestamps to the same monotonic UTC value. A stale writer or
  archived Agent cannot change either record. The two conditional updates are protected by
  a savepoint inside the caller-owned transaction.
- Permission grants remain empty and non-empty grant lists are rejected until Phase 6 defines
  the grant schema and authorized approval path. Provider parameter values are conservatively
  restricted to numeric/boolean JSON values and nested structures until provider-specific
  schemas are approved; no credential storage or secret resolution is introduced.
- Added `tests/test_agent_configuration.py` with real temporary SQLite database-file coverage
  for reads, defaults, full updates, revision increments, invalid documents, stale revisions,
  archived read-only behavior, unknown Agents, and per-Agent configuration independence.
  Added `docs/architecture/agent-configuration.md` and updated the README and Registry
  architecture document.
- No migration was required: the existing `agent_configs` table already contains the
  authoritative envelope, JSON payload, and timestamp columns. No roadmap checkbox was
  changed; `p3-config` remains unchecked pending independent review and exact-SHA validation.
- Validation status: pending Freebuff exact-SHA execution of the five authorized commands.
  Do not merge or tick the roadmap until ChatGPT accepts the raw report and independently
  reviews the exact PR diff.
- Role boundary: ChatGPT is the sole implementation and Git owner. Freebuff is validation-only
  and may pull the exact requested SHA, run only the five commands provided by ChatGPT, and
  return the raw results. Freebuff must not edit, commit, push, branch, create PRs, merge, or
  modify the roadmap.


## 32. Phase 3 `p3-config` — Technical Acceptance, Merge, Roadmap Synchronization, and Closure (2026-12-22)

- Mission: `p3-config` — «ذخیره و اعتبارسنجی تنظیمات مستقل هر ایجنت».
- PR #22: https://github.com/bagheri135/Agent/pull/22; branch
  `feature/p3-agent-config`; exact validated head
  `339d327bf67a355dac94f91eb39d9373b8aaa80b`.
- Independent review accepted the exact PR diff. The change adds per-Agent configuration
  retrieval and full-document updates; schema-version-1 validation; safe, structured
  diagnostics; revision compare-and-set; atomic Agent/config timestamp updates; stale-writer
  and archived-Agent protections; and focused temporary SQLite-file tests. Permission grants
  remain fail-closed until Phase 6 defines authorization and approval. Provider parameter
  strings remain rejected pending provider-specific schemas. No credentials or secret
  resolution were introduced, and no migration was needed because the existing
  `agent_configs` envelope already stores schema version, revision, JSON document, and
  timestamps.
- Freebuff validated the exact head SHA with a clean working tree before and after. All five
  commands exited 0: `uv sync --locked`, `uv run ruff check .`,
  `uv run ruff format --check .` (47 files already formatted),
  `uv run pytest` (48 passed), and `uv build` (sdist and wheel).
- GitHub Actions CI for the exact PR head completed successfully. GitHub reported the PR
  mergeable with a clean merge state and no base-branch divergence.
- PR #22 was squash-merged into `main`. Merge commit:
  `b2679268befc988aaa9eb1b3d8ed0a3cf40c9392`.
- After merge, ChatGPT checked only the existing `p3-config` checkbox in
  `docs/roadmap/Agent_Roadmap.html`; no task, identifier, description, order, phase, or
  scope was added or changed. Roadmap synchronization commit:
  `a7d48455c6b83ca2e54366201aacc6dbf5bbae8e`. The resulting official roadmap contains
  42 checked tasks out of 131; Phase 3 is 5/8.
- Updated `docs/architecture/agent-registry.md` to reflect that configuration retrieval,
  validation, and revisioned updates are now accepted on main through PR #22.
- Mission `p3-config` is **accepted, merged, roadmap-closed, and complete**. The next
  roadmap item, in strict order, is Phase 3 `p3-lifecycle` — «فعال‌سازی، توقف، غیرفعال‌سازی
  و آرشیو ایجنت»; no later item is authorized by this closure.


## 33. Phase 3 `p3-lifecycle` — Implementation Submitted for Exact-SHA Validation (2026-12-22)

- Mission: Phase 3 `p3-lifecycle` — «فعال‌سازی، توقف، غیرفعال‌سازی و آرشیو ایجنت».
- Implementation branch: `feature/p3-agent-lifecycle`, created from verified main baseline
  `9efc335967d654c39c93b0acf7b78dbc006d0f25`.
- Added `AgentLifecycleService` with Enable, Disable, Stop, and Archive operations. All
  transitions use a conditional update guarded by the expected source status and the observed
  `updated_at` value. Accepted status/timestamp changes are atomic; rejected and stale
  transitions leave persisted state unchanged.
- Enable validates the full persisted configuration through `AgentConfigurationService`.
  Disable prevents new work without requesting cancellation. Stop has the same disabled
  target state but returns an explicit cooperative-cancellation request for the future
  Orchestrator/Worker caller; it does not claim to terminate a process because Phase 3 has no
  Execution or Worker runtime.
- Archive is terminal and read-only, is allowed only from disabled, and sets `archived_at` and
  `updated_at` to the same monotonic UTC timestamp. The current schema has no Task or Schedule
  tables, so no dependent rows can exist. Before those records are introduced, their finality
  and inactivity checks must be added atomically before their admission paths are enabled.
- No migration was needed: the existing Agent table already has lifecycle status and timestamp
  columns plus constraints for allowed states and archived timestamp consistency.
- Added focused real-SQLite-file tests for valid transitions, invalid/repeated transitions,
  configuration-gated Enable, Stop-vs-Disable semantics, Archive timestamps and terminality,
  unknown IDs, and stale state handling. Added `docs/architecture/agent-lifecycle.md` and
  updated the Registry architecture document.
- No roadmap checkbox was changed. `p3-lifecycle` remains unchecked pending exact-head
  validation, independent review, and merge. Roadmap counts remain 42/131 overall and Phase 3
  5/8.
- Validation status: pending Freebuff exact-SHA execution of the five authorized commands.
  Freebuff remains validation-only and may pull the exact SHA, run only those five commands,
  and return raw outputs. ChatGPT is the sole implementation and Git owner.


## 34. Phase 3 `p3-lifecycle` — Technical Acceptance, Merge, Roadmap Synchronization, and Closure (2026-12-22)

- Mission: Phase 3 `p3-lifecycle` — «فعال‌سازی، توقف، غیرفعال‌سازی و آرشیو ایجنت».
- PR #23: https://github.com/bagheri135/Agent/pull/23; branch
  `feature/p3-agent-lifecycle`; exact validated head
  `50103e9f8bfb1765b6ba865634aad721af2b34b2`.
- Independent review accepted the exact PR diff. `AgentLifecycleService` implements Enable,
  Disable, Stop, and Archive with conditional compare-and-set updates guarded by expected
  source status and the observed `updated_at` version. Enable validates the persisted
  configuration and retains the pre-validation timestamp as its concurrency guard, preventing
  a configuration or metadata write during validation from being overwritten.
- Disable prevents future work without requesting cancellation. Stop transitions to disabled
  and returns an explicit cooperative-cancellation request for the future runtime caller; it
  does not claim that a process was terminated or cancellation delivered in Phase 3. Archive
  is terminal, allowed only from disabled, and atomically sets `archived_at` and `updated_at`.
  Task/Schedule dependency checks remain a required extension before those persistence and
  admission paths are introduced in later phases.
- No migration was required because the existing Agent schema already contains lifecycle
  status, `updated_at`, `archived_at`, and the relevant database constraints. No API,
  Scheduler, Worker, Execution, Task, Schedule, permission, or hard-delete scope was added.
- Freebuff independently validated the exact head SHA with a clean working tree before and
  after. All five authorized commands exited 0: `uv sync --locked`,
  `uv run ruff check .` (All checks passed), `uv run ruff format --check .`
  (50 files already formatted), `uv run pytest` (62 passed), and `uv build`.
- GitHub Actions CI for the exact same head SHA completed successfully
  (run 51164910680). GitHub reported the PR mergeable with a clean merge state, and the PR
  head remained unchanged at the validated SHA.
- PR #23 was squash-merged into `main`. Merge commit:
  `796cd213ef7391f5f8fd04bf72e49c2c910b1792`.
- After merge, ChatGPT checked only the existing `p3-lifecycle` checkbox in
  `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit:
  `e0d672716f1860ae4e5d6b884d54b66abff6cbe7`. The official roadmap now contains
  43 checked tasks out of 131; Phase 3 is 6/8. No task, identifier, description, ordering,
  phase, or scope was added or changed.
- Updated the lifecycle and Registry architecture documents to mark lifecycle implementation
  accepted on main. Mission `p3-lifecycle` is **accepted, merged, roadmap-closed, and
  complete**. The next authorized roadmap task, in strict existing order, is Phase 3
  `p3-tests` — «تست یکپارچه دیتابیس، Migration و Registry». No later roadmap item is
  authorized until this task is accepted and closed.


## 35. Phase 3 `p3-tests` — Implementation Submitted for Exact-SHA Validation (2026-12-22)

- Mission: Phase 3 `p3-tests` — «تست یکپارچه دیتابیس، Migration و Registry», the next
  unchecked task in the official roadmap after accepted `p3-lifecycle`.
- Implementation branch: `feature/p3-phase3-integration-tests`, created directly from
  verified `main` baseline `d7dfe95abe3689f231b2391d3d0434bf7a9675e8`.
- Added `tests/test_phase3_integration.py` with real temporary SQLite database-file coverage.
  The migration test upgrades a fresh file to Alembic head, verifies the version and exact
  schema tables, downgrades to base, verifies removal of domain tables/revision rows, and
  upgrades the same file to head again.
- The end-to-end Registry test exercises registration of multiple Agents, retrieval, listing,
  metadata update, independent configuration revisions, invalid configuration rejection,
  and the complete Enable/Disable/Stop/Archive workflow. It verifies cancellation semantics,
  invalid and repeated transitions, archived read-only behavior, and default versus explicit
  archived listing.
- The integration path uses the actual Alembic migration chain, SQLAlchemy Database sessions,
  Registry, configuration, and lifecycle services against the same on-disk SQLite database.
  It does not mock the persistence boundary.
- Added `docs/architecture/phase3-integration-tests.md` describing test scope, execution,
  disposable-database downgrade safety, and explicit exclusions. Linked it from
  `docs/architecture/overview.md`.
- No application behavior, migration, dependency, CI workflow, PostgreSQL acceptance, API,
  Task, Schedule, Execution, Worker, Scheduler, or runtime feature was added. The separate
  `p3-postgres` task remains untouched.
- No roadmap checkbox was changed. `p3-tests` remains unchecked pending independent review,
  exact-SHA Freebuff validation, and CI. Official Roadmap counts remain 43/131 overall and
  Phase 3 6/8.
- Validation status: pending. Freebuff must validate only the exact SHA supplied by ChatGPT
  using the five authorized commands. ChatGPT remains the sole implementation and Git owner;
  Freebuff remains validation-only.



## 36. Phase 3 `p3-tests` — Technical Acceptance, Merge, Roadmap Synchronization, and Closure (2026-12-22)

- Mission: Phase 3 `p3-tests` — «تست یکپارچه دیتابیس، Migration و Registry».
- PR #24: https://github.com/bagheri135/Agent/pull/24; branch
  `feature/p3-phase3-integration-tests`; exact validated head
  `d6e93bbd67c729a3fe5b1cc6ccc3e8b5e1b2290b`.
- Independent review accepted the four-file PR scope: two real-file SQLite integration tests,
  the integration-test architecture note, its overview link, and the project-state submission
  record. No application code, schema migration, dependency, CI workflow, or Roadmap scope
  was added.
- The migration integration test upgrades a fresh temporary SQLite database to Alembic head,
  verifies the exact schema and revision, downgrades only that disposable database to base,
  and re-upgrades the same database. The Registry integration test exercises persisted
  registration, retrieval/listing, metadata updates, independent configuration revisions,
  invalid configuration rejection, lifecycle transitions and rejected transitions, Stop
  cancellation semantics, and archived read-only/listing behavior.
- Freebuff validated the exact head SHA with a clean working tree before and after. All five
  authorized commands exited 0: `uv sync --locked`, `uv run ruff check .`,
  `uv run ruff format --check .` (52 files already formatted),
  `uv run pytest` (64 passed in 10.61s), and `uv build`.
- GitHub Actions CI for the exact same head SHA completed successfully:
  run `51167367026`; the quality job and all steps (dependency install, Ruff lint,
  format check, tests, and package build) succeeded. GitHub reported the PR mergeable and
  the head remained unchanged at the validated SHA.
- PR #24 was squash-merged into `main`. Merge commit:
  `4ed6f513735767faef1cfcd406b01fefcebf14f5`.
- After merge, ChatGPT checked only the existing `p3-tests` checkbox in
  `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit:
  `cf7735d8a09cb4adc6da106f50c17fbae70a348b`. The official roadmap now contains
  44 checked tasks out of 131; Phase 3 is 7/8. No task, identifier, description,
  ordering, phase, or scope was added or changed.
- The integration-test architecture document and Registry architecture deferred-work note
  were updated to reflect acceptance on main. The separate `p3-postgres` task remains
  unchecked and is the next authorized roadmap item in strict existing order.
- Mission `p3-tests` is **accepted, merged, roadmap-closed, and complete**. No later
  roadmap item is authorized until `p3-postgres` is accepted and closed.


## 37. Phase 3 `p3-postgres` — Implementation Submitted for Exact-SHA Validation (2026-12-22)

- Mission: PostgreSQL compatibility test and path documentation; existing roadmap item
  `p3-postgres` only. Baseline `main`: `5ef3ae4549e7f20b4834b63afeed6d47e03cd91b`.
- Branch: `feature/p3-postgres-compatibility`. Implementation scope: PostgreSQL 16 disposable CI service,
  pinned test-only psycopg driver, real PostgreSQL migration/Registry/configuration/lifecycle
  compatibility test, and PostgreSQL setup/dialect documentation.
- SQLite remains the default local-first database. No runtime dependency, database credential,
  production connection, new domain table, API, or runtime behavior is introduced.
- The PostgreSQL test refuses to run unless `AGENT_TEST_POSTGRES_URL` names the dedicated
  `agent_test` database and its public schema is empty; it performs a destructive
  upgrade/downgrade/re-upgrade cycle only in that disposable database.
- Roadmap checkbox remains unchanged and unchecked. Roadmap count remains 44/131; Phase 3
  remains 7/8. No other roadmap item is included.
- Initial CI on implementation SHA `f89211df235abc6a70a5cc0634121feb44495ee2`
  started PostgreSQL 16 successfully and executed the integration test, but failed during
  downgrade: PostgreSQL rejected `ALTER TABLE agents DROP CONSTRAINT fk_agents_config`
  because deferred FK trigger events remained pending after row-level DELETEs in the same
  Alembic transaction. The local Freebuff run did not exercise this path because the
  PostgreSQL test was skipped without a local database URL.
- Corrective change removes redundant row-level DELETEs from the PostgreSQL downgrade path:
  dropping the disposable Registry tables already removes their rows, and avoids pending
  deferred-trigger events before DDL. SQLite's separate downgrade path is unchanged.
- Status: corrective commit submitted; exact-head Freebuff validation and a successful
  PostgreSQL-enabled GitHub Actions run are required before acceptance. Do not merge or tick
  `p3-postgres` until both pass and the complete PR diff is independently reviewed.
- Freebuff remains validation-only and may run only the five authorized commands against the
  exact SHA provided by ChatGPT. ChatGPT retains all implementation and Git responsibilities.


## 38. Phase 3 `p3-postgres` — Technical Acceptance, Merge, Roadmap Synchronization, and Closure (2026-12-22)

- Mission: PostgreSQL compatibility test and path documentation; existing roadmap item
  `p3-postgres` only.
- PR #25: https://github.com/bagheri135/Agent/pull/25; branch
  `feature/p3-postgres-compatibility`; exact validated head
  `4fd053b1e81c31c517d0170051a7e18dd754e639`.
- Independent review accepted the eight-file PR scope: PostgreSQL 16 CI service, exact-pinned
  test-only psycopg driver, real PostgreSQL integration coverage, PostgreSQL test-path
  documentation, directly related architecture updates, and the corrective PostgreSQL
  downgrade change. The downgrade no longer issues redundant row DELETEs before dropping
  the disposable Registry tables, avoiding pending deferred-FK trigger events in PostgreSQL.
- Freebuff validated the exact head SHA with a clean working tree before and after. All five
  authorized commands exited 0: `uv sync --locked`, Ruff format check, Ruff lint,
  `uv run pytest` (64 passed, 1 skipped because the local PostgreSQL URL was intentionally
  unset), and `uv build`.
- GitHub Actions CI for the exact same SHA completed successfully (run 51177936191).
  PostgreSQL 16 service reached healthy state; the pinned driver installed; lint, format,
  tests, and build succeeded. The CI pytest output was **65 passed**, confirming the
  PostgreSQL integration test executed rather than skipped.
- PR #25 was squash-merged into `main`. Merge commit:
  `f9c7fac3ab9bc3468b0421f717c305d42a8f34c3`.
- After merge, ChatGPT checked only the existing `p3-postgres` checkbox in
  `docs/roadmap/Agent_Roadmap.html`. This closure synchronization updates the official
  count to 45/131 overall and Phase 3 to 8/8. No task, identifier, description, order,
  phase, or scope was added or changed.
- PostgreSQL compatibility documentation now records acceptance on main. SQLite remains
  the default local-first backend; PostgreSQL 16 is the verified compatibility baseline,
  not a production deployment guarantee.
- Phase 3 is **accepted, merged, roadmap-closed, and complete**. The next authorized task
  in strict roadmap order is Phase 4 `p4-scheduler` — «طراحی Scheduler مستقل از چرخه
  درخواست‌های API». No later Phase 4 task is included in this mission.


## 39. Phase 4 `p4-scheduler` — Dedicated Scheduler Process Design Submitted (2026-12-22)

- Mission: the first Phase 4 roadmap task only: `p4-scheduler` — «طراحی Scheduler مستقل از چرخه درخواست‌های API».
- Main baseline after Phase 3 closure: `0d943daf108580bccbd9d867dcf5cff9975ce736`.
- Phase 3 is closed: PR #25 was squash-merged as `f9c7fac3ab9bc3468b0421f717c305d42a8f34c3`; the repository-preserving roadmap/state synchronization commit is `0d943daf108580bccbd9d867dcf5cff9975ce736`. The official roadmap is 45/131 and Phase 3 is 8/8.
- Created branch `feature/p4-scheduler-design` from the verified main baseline.
- This submission defines the Scheduler as a dedicated long-lived process independent of FastAPI request handling and API lifespan. It specifies explicit construct/start/run/graceful-shutdown boundaries, responsibilities and exclusions, clock/time-zone requirements, failure isolation, least-privilege constraints, and interfaces to the remaining Phase 4 tasks.
- ADR 0014 records the process boundary. APScheduler 3.11.x is selected as an adapter-level trigger-engine candidate only; no dependency, runtime scheduler, Schedule table, queue, migration, API, Worker, or dispatch implementation is introduced.
- Durable dispatch, interval/cron/one-shot semantics, minute precision, idempotency, concurrency, recovery, and integration/load tests remain excluded and are owned by their exact later roadmap items.
- No roadmap checkbox was changed. `p4-scheduler` remains unchecked pending independent review and exact-SHA Freebuff validation. The next roadmap item after its acceptance is `p4-dispatch`; no later item is authorized.
- Freebuff is validation-only. ChatGPT owns implementation, review, Git operations, and roadmap/state synchronization.


## 40. Phase 4 `p4-scheduler` — Technical Acceptance, Merge, Roadmap Synchronization, and Closure (2026-12-22)

- Mission: `p4-scheduler` — «طراحی Scheduler مستقل از چرخه درخواست‌های API».
- PR #26: https://github.com/bagheri135/Agent/pull/26; branch `feature/p4-scheduler-design`.
- Final exact validated head: `e606a0ba98e25d89c3c38f33059e0848ba505dab`. Freebuff confirmed the branch ref and detached HEAD matched this SHA, the working tree was clean before and after, and all five authorized commands exited 0: `uv sync --locked`, `uv run ruff format --check .` (56 files), `uv run ruff check .`, `uv run pytest` (64 passed, 1 skipped because the local PostgreSQL URL was intentionally unset), and `uv build`.
- GitHub Actions CI for the exact same SHA succeeded (run `51180693231`). GitHub reported PR #26 mergeable.
- Independent review identified and corrected two documentation inconsistencies on the PR branch before final validation: the architecture status vocabulary now defines `Designed`, and the Modular Monolith description explicitly allows separately supervised local processes while retaining one codebase and no microservice boundary. The corrected final SHA above was revalidated by Freebuff and CI.
- PR #26 was squash-merged into `main` as `de3bf56499fbfb67b53de73e39fb7cf2534531b0`.
- After merge, only the existing `p4-scheduler` checkbox was checked in `docs/roadmap/Agent_Roadmap.html`. The official Roadmap now contains 46 checked tasks out of 131; Phase 3 remains 8/8 and Phase 4 is 1/8. No task, identifier, title, order, phase, or scope was added or changed.
- The Scheduler design and ADR 0014 are accepted on `main`. No Scheduler runtime, dependency, Schedule schema, queue, Dispatch implementation, API, Worker, or migration was introduced by this mission.
- Mission `p4-scheduler` is **accepted, merged, roadmap-closed, and complete**. The next authorized task in strict Roadmap order is Phase 4 `p4-dispatch` — «ساخت Dispatch Layer و صف پایدار مبتنی بر دیتابیس». No later Phase 4 task is authorized until this task is accepted and closed.
- ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization. Freebuff remains validation-only.


## 41. Phase 4 `p4-dispatch` — Durable Dispatch Implementation Submitted (2026-12-22)

- Mission: the next official Roadmap task after accepted `p4-scheduler`: `p4-dispatch` — «ساخت Dispatch Layer و صف پایدار مبتنی بر دیتابیس».
- Main baseline: `c4356ce164985107b572608c6c7f2aeb52db5ffd`, containing PR #26 merge `de3bf56499fbfb67b53de73e39fb7cf2534531b0` and the verified `p4-scheduler` closure synchronization. The official Roadmap is 46/131; Phase 3 is 8/8; Phase 4 is 1/8.
- Implementation branch: `feature/p4-durable-dispatch`.
- Scope: database-backed Task persistence, transactional queue-sequence allocation, validated Dispatch admission, Agent-enabled gating, Agent-default snapshots, priority/FIFO ordering, and SQLite/PostgreSQL migration compatibility.
- The Task type catalog is an injected validation boundary and remains a Phase 5 implementation. Schedule FK validation and occurrence idempotency, queue claiming, retries, Execution records, Worker leases, and recovery remain excluded and owned by their existing later Roadmap tasks.
- Added migration `0003_durable_task_queue`, SQLAlchemy Task/QueueCounter mappings, `DispatchLayer`, real-file SQLite persistence/order/rollback tests, and PostgreSQL dispatch persistence coverage in the PostgreSQL CI path. Added ADR 0015 and the Dispatch architecture document.
- No Roadmap checkbox was changed for this submission. `p4-dispatch` remains unchecked pending independent review, exact-SHA Freebuff validation, and CI.
- Freebuff remains validation-only. ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.


## 42. Phase 4 `p4-dispatch` — Technical Acceptance, Merge, Roadmap Synchronization, and Closure (2026-12-22)

- Mission: `p4-dispatch` — «ساخت Dispatch Layer و صف پایدار مبتنی بر دیتابیس».
- PR #27: https://github.com/bagheri135/Agent/pull/27; branch `feature/p4-durable-dispatch`.
- Final exact validated head: `c541fb791c66162ff2d807cba3eb7a5fcef017d8`. Freebuff confirmed the remote branch SHA and detached HEAD matched, the working tree was clean before and after, and all five authorized commands exited 0: `uv sync --locked`, `uv run ruff format --check .` (61 files), `uv run ruff check .`, `uv run pytest` (82 passed, 1 skipped because the local PostgreSQL URL was intentionally unset), and `uv build`.
- GitHub Actions CI for the exact same SHA completed successfully (run `51195105695`). The PostgreSQL 16 service was healthy, the pinned PostgreSQL driver installed, and the CI test run completed with **83 passed**, proving the PostgreSQL compatibility and Dispatch persistence test executed rather than skipped. Ruff lint, formatting, and package build all succeeded.
- Independent review covered the full PR diff, Dispatch transaction boundary, Task/QueueCounter mappings, migration and downgrade, SQLite persistence/order/rollback tests, PostgreSQL migration/Dispatch round-trip coverage, architecture documentation, and ADR 0015. The implementation preserves the roadmap boundary: no Task execution, Worker claim, retry engine, Schedule FK/idempotency, leases, or recovery was added.
- PR #27 was squash-merged into `main` as `b27cd36df47c03db13368a8862a7b0f84209cc07`.
- After merge, only the existing `p4-dispatch` checkbox was checked in `docs/roadmap/Agent_Roadmap.html`. The official Roadmap now contains 47 checked tasks out of 131; Phase 3 remains 8/8 and Phase 4 is 2/8. No task, identifier, title, order, phase, or scope was added or changed.
- The durable Dispatch admission layer is accepted and available on `main`. The next authorized task in strict Roadmap order is Phase 4 `p4-intervals` — «پشتیبانی از Interval، Cron و اجرای یک‌باره». No later Phase 4 task is authorized until this task is accepted and closed.
- ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization. Freebuff remains validation-only.


## 43. Phase 4 `p4-intervals` — Persistent Schedule Definitions and Trigger Semantics Submitted (2026-12-22)

- Mission: the next official Roadmap task after accepted `p4-dispatch`: `p4-intervals` — «پشتیبانی از Interval، Cron و اجرای یک‌باره».
- Main baseline: `79a405cb0102bcb892962cb396fa660d98a7cd94`; implementation branch: `feature/p4-intervals`.
- Submitted implementation commits: `414e6a55eb68b2ed59b11994e71e502ad0b7c57b` (Schedule ORM mapping, migration 0004, trigger evaluator and Schedule service), `bb74e7ad8af47b2c4d56359a3337f431fab65f6c` (trigger, persistence, migration and PostgreSQL test coverage), and `4046b1acc4590ef13aec41901bec3c6e0808203d` (architecture, ADR, and project-state documentation).
- Adds migration `0004_schedule_definitions` and the persistent `schedules` table with Agent ownership FK, task submission definition, trigger kind/document, IANA timezone, lifecycle status, and UTC timestamps.
- Adds `ScheduleService` for validated create/get/list operations and deterministic `next_fire_time` calculations for Interval, five-field POSIX Cron, and one-time triggers.
- Trigger contracts: Interval is anchored to an explicit timezone-aware start instant and bounded to 1–31,536,000 seconds; Cron supports numeric fields, lists, ranges, and steps with standard Sunday=0/7 and DOM/DOW OR semantics; one-time timestamps must include an explicit UTC offset and are canonicalized to UTC.
- Timezone contract: Cron retains an IANA timezone. Nonexistent local times during DST spring-forward are skipped; during a DST fall-back fold only the first local-time occurrence is selected. All calculated/persisted instants are UTC. These rules are documented in ADR 0016 and `docs/architecture/schedule-expressions.md`.
- Tests cover persisted Schedule round-trip, interval anchoring, cron field semantics, DST gap/fold behavior, one-time strict-after semantics, invalid definitions, input JSON/size validation, migration upgrade/downgrade, and PostgreSQL Schedule persistence.
- Explicit exclusions remain: Scheduler process/runtime, due-occurrence dispatch, Task-to-Schedule FK and occurrence uniqueness, idempotency, minute-level wake-up/misfire policy, concurrency/leases, recovery, Workers, and execution. No Roadmap checkbox has been changed.
- This is an implementation submission only. Acceptance requires independent review, exact-SHA Freebuff validation, and GitHub CI including PostgreSQL 16. Freebuff remains validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.


## 44. Phase 4 `p4-intervals` — Accepted, Merged, and Roadmap-Closed (2026-12-22)

- Mission: `p4-intervals` — «پشتیبانی از Interval، Cron و اجرای یک‌باره».
- PR #28: https://github.com/bagheri135/Agent/pull/28; branch `feature/p4-intervals`.
- Final exact validated head: `985448dfd028d32c4c6d8f5629b99636c077abe3`. Freebuff confirmed `ls-remote` matched the target, final HEAD equaled the target, and the working tree was clean before and after.
- Exact-SHA validation passed: `uv sync --locked`, `uv run ruff format --check .` (66 files), `uv run ruff check .`, `uv run pytest` (99 passed, 1 skipped), and `uv build`. All 10 Schedule tests and all 7 migration tests passed. PostgreSQL-specific test was skipped locally because `AGENT_TEST_POSTGRES_URL` was unset; GitHub Actions CI on this exact SHA completed successfully (run 51205816716, conclusion success).
- PR #28 was squash-merged into `main` as merge commit `453a611ff072574395d6f872b4538d2ae4e45961`.
- Only the official `p4-intervals` checkbox was then checked in `docs/roadmap/Agent_Roadmap.html`; roadmap synchronization commit: `20405ba24690d28c426f84545f89084d96fce024`. The Roadmap remains 131 tasks; 48 checked, 83 remaining; Phase 4 is 3/8. No task, identifier, title, order, phase, or scope was added or changed.
- Implementation includes persistent Schedule definitions, Interval/Cron/one-time trigger semantics, explicit IANA timezone and DST behavior, migration, Schedule service, architecture documentation, ADR 0016, and SQLite/PostgreSQL coverage. The scope boundary remains intact: no scheduler runtime, due-occurrence dispatch, Task-to-Schedule FK or occurrence uniqueness, idempotency, minute-level polling/misfire policy, concurrency/leases, recovery, Workers, or execution.
- Next Roadmap task in strict order: `p4-minute` — «اجرای زمان‌بندی دقیقه‌ای و تعریف رفتار تأخیر». It is not started or checked. No subsequent task is authorized before its independent acceptance and closure.
- Freebuff remains validation-only. ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.

## 45. Phase 4 `p4-minute` — Minute Cadence and Delay Policy Implementation Submitted (2026-12-22)

- Mission: official Roadmap task `p4-minute` — «اجرای زمان‌بندی دقیقه‌ای و تعریف رفتار تأخیر». Implementation branch: `feature/p4-minute`; baseline: `453a611ff072574395d6f872b4538d2ae4e45961` (accepted `p4-intervals` merge).
- Added `src/agent/minute_scheduler.py`: a controllable minute-aligned evaluator with timezone-aware clock, UTC minute windows, active Schedule loading, due-occurrence callback, per-Schedule error isolation, and `run_forever(stop_event)` lifecycle. It is not coupled to FastAPI request handling.
- Timing decision: 60-second target polling cadence; evaluates latest completed window `(window_start, window_end]`; target due-intent latency is one polling period (60 seconds), excluding OS/process scheduling delay. Every occurrence within the window is enumerated, bounded to 60 per Schedule per tick.
- Lateness decision: latest-window-only, skip older windows after a long pause; no unbounded catch-up or stale-job burst. Durable restart recovery is deferred to `p4-recovery`.
- Duplicate delivery is not claimed to be prevented; stable occurrence keys and atomic suppression remain owned by `p4-idempotency`. Callback must hand off to Dispatch and must not execute Agent code.
- Added real migrated SQLite tests in `tests/test_minute_scheduler.py` for minute-window boundaries, multiple Interval occurrences per tick, latest-window-only behavior, and rejection of naive clock values.
- Added `docs/architecture/schedule-minute.md`, updated `docs/architecture/scheduler.md`, and ADR 0017 `docs/decisions/0017-minute-scheduler-cadence.md` recording chosen values and boundaries before validation.
- No Roadmap checkbox has been changed. This is an implementation submission awaiting independent review, exact-SHA Freebuff validation, and GitHub CI. The official Roadmap remains 48/131; Phase 4 remains 3/8.
- Explicitly excluded: idempotency/deduplication, concurrency/leases, durable catch-up/recovery, Worker execution, task runtime, load/concurrency tests, and Roadmap closure.
- Freebuff remains validation-only. ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.

## 46. Phase 4 `p4-minute` — Accepted, Merged, Roadmap-Synchronized, and Closed (2026-12-22)

- Mission: official Roadmap task `p4-minute` — «اجرای زمان‌بندی دقیقه‌ای و تعریف رفتار تأخیر» only.
- PR #29: https://github.com/bagheri135/Agent/pull/29; branch `feature/p4-minute`; validated implementation head: `e8d3424da2e6bb47d85f20839b9c43dd341a78fe`.
- Freebuff's third exact-SHA validation passed with remote ref and HEAD matching the target, clean working tree before/after, and all five checks green: `uv sync --locked`, `ruff format --check .` (70 files), `ruff check .`, `pytest` (102 passed, 1 skipped), and `uv build`. Minute scheduler tests: 3 passed; Schedule tests: 17 passed; migration tests: 8 passed. PostgreSQL compatibility test skipped locally because `AGENT_TEST_POSTGRES_URL` was unset.
- GitHub Actions had no workflow run for the validated SHA. Commit status had `pending` with zero status contexts; Sourcery skipped due monthly quota, SonarCloud and Freebuff Web remained queued. This is recorded as an external CI/check-suite limitation, not a successful Actions CI result.
- PR branch had fallen behind the two latest main documentation commits and GitHub initially reported merge conflicts. ChatGPT reconciled the current main Roadmap and accepted p4-intervals state into the feature branch, created a two-parent reconciliation commit `1e6b6300cf3ea283a623024fdd4028d7ec03dcee`, then successfully squash-merged PR #29.
- PR #29 squash merge commit: `58a09cd4fc5417290e39e44e7c7701e4933ac65a`.
- After merge, only the existing `p4-minute` checkbox was checked in `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `9be59766162f02097c4f5a90d6aaf6dbc31955c3`. Official Roadmap count is now 49/131; Phase 4 is 4/8. No task, identifier, title, order, phase, or scope was added or changed.
- Implementation delivers UTC minute-aligned polling, completed-minute `(start,end]` windows, up to 60 occurrence enumeration per Schedule per tick, per-Schedule error isolation, and latest-window-only skip behavior for late wakeups. Exactly-once delivery, durable catch-up, leases, Worker execution, and production service wiring remain out of scope for this task and assigned to later Roadmap items.
- Mission `p4-minute` is accepted, merged, roadmap-closed, and complete based on exact-SHA Freebuff validation and independent review; the absence of GitHub Actions CI is explicitly retained as a check-suite limitation above.
- Next authorized Roadmap task in strict order: Phase 4 `p4-idempotency` — «جلوگیری از اجرای تکراری Jobها با Idempotency». No later task is authorized until it is accepted and closed. Freebuff remains validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.


## 47. Phase 4 `p4-idempotency` — Durable Occurrence Idempotency Implementation Submitted (2026-12-22)

- Mission: official Roadmap task `p4-idempotency` — «جلوگیری از اجرای تکراری و طراحی Idempotency» only.
- Baseline: `f9d3797bcc2adcb099ca1d4911fbd9aaff1cad26`, accepted `p4-minute` main closure. Branch: `feature/p4-idempotency`.
- Added Task persistence fields `idempotency_key` and `idempotency_payload_hash`, with a unique partial index for non-null keys, plus Alembic migration `0005_task_idempotency` following `0004_schedule_definitions`.
- Dispatch now derives a deterministic scheduled-occurrence key from Schedule UUID plus UTC-normalized occurrence timestamp. Manual submissions can provide their own key; missing manual keys retain legacy non-idempotent behavior.
- SQLite/PostgreSQL dialect-native `INSERT ... ON CONFLICT DO NOTHING` is the atomic uniqueness arbiter. Repeated key + same immutable payload returns the original Task and does not allocate another queue sequence. Same key + different payload raises `IdempotencyConflictError`.
- Submission fingerprint includes Agent, task type/version, input JSON, source kind, Schedule ID, and scheduled instant. The database unique index provides race-safe durable admission suppression across process restarts.
- Added `tests/test_dispatch_idempotency.py` covering repeat suppression/queue-sequence stability, same-key payload conflict, automatic Schedule occurrence key generation, UTC occurrence identity, and distinct keys.
- Added ADR 0018 and updated Dispatch and minute-scheduler architecture docs. This is implementation submission only; no Roadmap checkbox has been changed.
- Scope exclusions: exactly-once execution or external side effects, Worker claiming, concurrency leases/leader election, catch-up/recovery, runtime wiring, and end-to-end/load tests remain assigned to their exact later Roadmap tasks.
- Pending independent technical review, exact-SHA Freebuff validation, and GitHub CI/PostgreSQL evidence. Freebuff remains validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.
- Next official task remains blocked until this mission is accepted and closed; no later task is authorized.

## 48. Phase 4 `p4-idempotency` — Accepted, Merged, Roadmap-Synchronized, and Closed (2026-12-22)

- Mission: official Roadmap task `p4-idempotency` — «جلوگیری از اجرای تکراری و طراحی Idempotency» only.
- PR #30: https://github.com/bagheri135/Agent/pull/30; branch `feature/p4-idempotency`; exact validated implementation SHA: `06c65e65ebe6accb3f58858dd9e38061679d072e`.
- Freebuff's fifth exact-SHA validation confirmed branch/remote/HEAD agreement, clean working tree before and after, and successful dependency sync, Ruff format check (73 files), Ruff lint, full pytest (107 passed, 1 skipped), focused idempotency tests (5 passed), migration/integration tests (8 passed), and package build (wheel and sdist). SQLite migration execution passed. The local PostgreSQL-specific test was skipped because `AGENT_TEST_POSTGRES_URL` was unset.
- GitHub Actions CI for the exact same SHA completed successfully (run `51240688295`). The `quality` job succeeded, including PostgreSQL test-driver installation, test execution, Ruff lint/format, and package build; PostgreSQL service initialization also succeeded. This CI result supplies the PostgreSQL-enabled verification that was unavailable in Freebuff's local environment. Sourcery was skipped and SonarQube/Freebuff Web remained queued; these optional checks are not represented as successful.
- Independent review covered the complete PR diff, Task model and partial unique index, Alembic migration `0005_task_idempotency`, SQLite/PostgreSQL conflict-target semantics, Dispatch admission and queue-sequence behavior, idempotency tests, ADR 0018, and Dispatch/Scheduler architecture documentation. The implementation provides at-most-one durable Task admission per non-null key; it does not claim exactly-once execution or external side effects.
- PR #30 was squash-merged into `main` as `e34b9b73a0e2f58e965cbc307eed3e15d5c0c695`.
- After merge, only the existing `p4-idempotency` checkbox was checked in `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `6306cf60dd4bda59ebca30b23f9bf5b9c2436245`. The official Roadmap remains 131 tasks; 50 checked and 81 remaining. Phase 4 is now 5/8; Phase 3 remains 8/8. No task, identifier, title, order, phase, or scope was added or changed.
- Mission `p4-idempotency` is accepted, merged, roadmap-closed, and complete. The next authorized task in strict Roadmap order is Phase 4 `p4-concurrency` — «کنترل هم‌زمانی، قفل و سیاست جلوگیری از تداخل». No later task is authorized until it is accepted and closed.
- Freebuff remains validation-only. ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.


## 49. Phase 4 `p4-concurrency` — Fenced Schedule Concurrency Leases Submitted (2026-12-22)

- Mission: official Roadmap task `p4-concurrency` — «کنترل هم‌زمانی، قفل و سیاست جلوگیری از تداخل» only. Baseline `main`: `1e02eb3d861f89ff9fc637ceb858d86559ca7008`; branch: `feature/p4-concurrency`.
- Implementation commit: `ba79eddd8d9c5f5933cc0c8b32403ec65acdff20`; formatting follow-up: `1750f0cf6dac2972f16a988cd9b8c0a4ad89979e`; PostgreSQL concurrent-contender test: `41bc77e37612d43c0be5ec66c347d16295269008`. The final branch validation head is recorded in the handoff after this state synchronization commit.
- Adds a Schedule-scoped concurrency lease table and `ScheduleConcurrencyService`. The policy is one unexpired scheduled Task lease per Schedule; different Schedules may proceed concurrently, and manual Tasks are outside this policy. Busy acquisition is non-blocking and returns `None`.
- Leases default to 300 seconds (allowed range 1–86,400 seconds), are bound to the exact Schedule and scheduled Task, and support renew/release with an owner UUID and monotonically increasing fencing token. Expired leases can be atomically taken over; stale owners cannot renew or release a successor's lease. Release expires rather than deletes the row, preserving fencing history.
- Uses SQLite/PostgreSQL native upsert with an expiry predicate and `RETURNING` as the atomic acquisition arbiter. Adds migration `0006_schedule_concurrency`, ORM mapping, focused lifecycle/ownership/expiry tests, Alembic migration assertions, and a PostgreSQL two-connection barrier test asserting exactly one concurrent lease contender wins. ADR 0019 and `docs/architecture/schedule-concurrency.md` record the policy and boundaries.
- This is a persistence primitive only. Worker claim/execute integration, automatic heartbeat, Task defer/retry state transitions, global Agent concurrency limits, Scheduler leader election, exactly-once effects, and recovery orchestration are excluded. A future Worker must acquire before scheduled execution, renew while active, pass fencing tokens to downstream systems that support them, and release on terminal completion.
- No official Roadmap checkbox has been changed. Independent technical review, exact-SHA Freebuff validation, and GitHub CI/PostgreSQL evidence are pending. Freebuff remains validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.


## 50. Phase 4 p4-concurrency — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-23)

- Mission: official Roadmap task p4-concurrency — «کنترل هم‌زمانی، قفل و سیاست جلوگیری از تداخل» only.
- PR #31: https://github.com/bagheri135/Agent/pull/31; branch feature/p4-concurrency; validated exact head 61420b69c900a8c45213678ef00648aeed1d2d90.
- Independent review accepted the implementation: one durable Schedule-scoped lease row, atomic SQLite/PostgreSQL upsert with expiry predicate and RETURNING, bounded renewal, expiry takeover with monotonically increasing fencing token, and owner/task/schedule/token-checked renewal and release. The implementation is deliberately a persistence primitive; Worker execution integration, heartbeat, retry/defer, global concurrency caps, leader election, exactly-once external effects, and recovery orchestration remain excluded.
- The final correction commit 61420b69c900a8c45213678ef00648aeed1d2d90 updated only the PostgreSQL round-trip test's post-re-upgrade schema expectation to include schedule_concurrency_locks.
- Exact-SHA Freebuff validation confirmed remote/target/HEAD equality, clean working tree before and after, dependency sync, Ruff format and lint, focused tests, full suite, and package build all successful. Full pytest passed; local PostgreSQL was skipped because AGENT_TEST_POSTGRES_URL was unset.
- GitHub Actions CI for the exact validated SHA succeeded: run 51264596694, job quality (job ID 158354542917). PostgreSQL service initialization, pinned driver installation, Ruff lint, Ruff format, Run tests, and Build package all succeeded. This provides the PostgreSQL-enabled CI verification unavailable locally.
- PR #31 was marked ready for review after acceptance and squash-merged into main as 599762b126bad2395543d1abf8f39e3068b1ce73. GitHub confirms PR closed and merged.
- After merge, only the existing p4-concurrency checkbox was checked in the authoritative docs/roadmap/Agent_Roadmap.html; Roadmap synchronization commit: 40f8746bcda101181ba88abce2b26a9418e65725. The Roadmap remains 131 tasks; 51 checked and 80 remaining. Phase 4 is 6/8. No task, identifier, title, order, phase, or scope was added or changed.
- Mission p4-concurrency is accepted, merged, roadmap-closed, and complete. The next authorized task in strict Roadmap order is Phase 4 p4-recovery — «بازیابی Jobهای ازدست‌رفته پس از Restart یا Crash». No later task is authorized until it is independently accepted and closed.
- Freebuff remains validation-only. ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.

## 51. Phase 4 p4-recovery — Durable Missed-Occurrence Recovery Submitted (2026-12-23)

- Mission: the next official Roadmap task `p4-recovery` — «بازیابی Jobهای ازدست‌رفته پس از Restart یا Crash» only. Baseline: `d88672675e6c8c9b5a96ff8bb8d01630f4a713ae`; branch: `feature/p4-recovery`.
- Implementation persists one recovery cursor per Schedule in `schedule_recovery_cursors`. A new cursor starts at Schedule `created_at`; it advances only after the synchronous durable Dispatch callback succeeds.
- MinuteScheduler now replays occurrences strictly after the cursor through the latest completed UTC minute. Recovery is chronological and bounded to 60 occurrences per Schedule per tick; backlog is retained and drained by later ticks, with no age-based discard.
- A crash after Dispatch commit but before cursor commit may redeliver an occurrence. The existing Schedule UUID + UTC instant idempotency key makes this safe at queue admission and returns the original Task. This is at-least-once callback delivery, not exactly-once execution.
- Migration `0007_schedule_recovery_cursors`, recovery service, restart/backlog/failure tests, ADR 0020, and `docs/architecture/schedule-recovery.md` are included in the implementation submission.
- Scope exclusions: Worker claiming/execution, retry runtime, heartbeat, leader election, global concurrency, and the separate `p4-tests` load/end-to-end task. No Roadmap checkbox has been changed.
- Initial exact-SHA validation on `65eda831ae822f80848856d451526e03b934f36f` failed: SQLite returned naive cursor timestamps for generic DateTime columns, causing all recovery passes to fail; Ruff formatting/lint and the older Phase 3 migration schema assertion also failed. Corrective work is now committed on the same mission; the current exact branch head is `32d546298a432730f0f61dd8f53d412591a0d6e9`. No Roadmap checkbox has been changed. Freebuff remains validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.


## 52. Phase 4 p4-recovery — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-23)

- Mission: official Roadmap task `p4-recovery` — «بازیابی Jobهای ازدست‌رفته پس از Restart یا Crash» only. Validated exact PR head: `c227a88e41b80bd1e22bd2b01e484992f227d985`.
- Independent review accepted the implementation: durable per-Schedule cursor in `schedule_recovery_cursors`, initialized from Schedule `created_at`; chronological replay through the latest completed UTC minute; maximum 60 recovered occurrences per Schedule per tick; retained backlog; cursor advancement only after synchronous durable Dispatch succeeds; monotonic cursor updates; and stable Schedule UUID + UTC occurrence idempotency across the Dispatch-commit/cursor-commit crash boundary. This guarantees at-most-one Task admission per occurrence key, not exactly-once Worker execution or external side effects.
- Migration `0007_schedule_recovery_cursors`, recovery service, MinuteScheduler integration, SQLite/PostgreSQL migration assertions, focused recovery tests, ADR 0020, and recovery architecture documentation were reviewed. Scope remains limited to p4-recovery; Worker execution, retry runtime, heartbeat, leader election, global concurrency, and the separate p4-tests task remain excluded.
- Exact-SHA Freebuff validation passed: `uv sync --locked`; Ruff format (82 files) and lint; focused tests (13 passed, 1 skipped); full suite (120 passed, 1 skipped); and `uv build`. Local PostgreSQL was skipped because `AGENT_TEST_POSTGRES_URL` was unset; the PostgreSQL-enabled CI job passed.
- GitHub Actions CI for exact head `c227a88e41b80bd1e22bd2b01e484992f227d985` succeeded: run `51272826117`, including tests and package build.
- PR #32 (`feature/p4-recovery`) was changed from Draft to ready for review and squash-merged into `main`. GitHub confirmed merge success. Squash merge commit: `8d66cd57c97e8bf05fbe508e538a0d6b2782d1b0`.
- After merge, only the existing `p4-recovery` checkbox was checked in the authoritative `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `fc6bdb7f9eaf3a25698629c63548b73a3ab04c23`. The Roadmap task inventory, identifiers, titles, order, phases, and scope were not changed. Progress is now 52/131 tasks (approximately 40%); Phase 4 is 7/8. `p4-tests` remains the sole open task in Phase 4.
- Mission `p4-recovery` is accepted, merged, roadmap-closed, and complete. The next authorized task in strict Roadmap order is Phase 4 `p4-tests` — «تست زمان‌بندی، فشار، هم‌زمانی و بازیابی». No later task is authorized until it is independently accepted and closed.
- Freebuff remains validation-only. ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.


## 53. Phase 4 p4-tests — Scheduler, Pressure, Concurrency, and Recovery Acceptance Tests In Progress (2026-12-23)

- Mission: implement only the existing official Roadmap task `p4-tests` — «تست زمان‌بندی، فشار، هم‌زمانی و بازیابی». Baseline: `6201f4f57d2d1bf2e1674210db5f4f0cfa905fb5`; branch: `feature/p4-tests`. The authoritative Roadmap checkbox remains unchecked.
- Scope is acceptance testing of the existing Phase 4 scheduler/Dispatch/recovery/concurrency contracts. Production behavior, APIs, schema, dependencies, roadmap task inventory, and later-phase Worker/Runtime functionality are out of scope. If a test exposes a product defect, stop and report the evidence before changing production code or expanding scope.
- Test coverage added:
  - `tests/test_phase4_scheduler_acceptance.py`: deterministic minute-boundary/late-wakeup behavior; multi-Schedule pressure with the 60-occurrence per-Schedule per-tick bound and retained backlog; end-to-end durable Dispatch + recovery across closing and reopening the SQLite database, with stable unique occurrence keys and queue sequence continuity.
  - `tests/test_postgres_compatibility.py`: simultaneous PostgreSQL Dispatch of the same Schedule occurrence must return the same Task ID and persist exactly one row for its idempotency key. Existing PostgreSQL migration, lifecycle, and Schedule lease contention coverage remains in place.
  - Existing `tests/test_minute_scheduler.py`, `tests/test_schedule_concurrency.py`, `tests/test_dispatch_idempotency.py`, and PostgreSQL compatibility coverage remain part of the acceptance suite.
- Acceptance criteria:
  1. Deterministic scheduler timing tests prove boundary delay and late-wakeup catch-up without wall-clock sleeps.
  2. Pressure tests prove each Schedule is bounded to at most 60 recovered occurrences per tick, independent Schedules make progress, backlog is retained, and replay order is chronological with no duplicate occurrence timestamps.
  3. Concurrent PostgreSQL Dispatch for one identical Schedule occurrence returns one canonical Task and persists exactly one row; existing concurrent lease acquisition admits exactly one live owner and rejects stale fencing tokens.
  4. Restart/recovery integration closes and reopens the database, resumes from the durable cursor, drains the remaining backlog, preserves monotonic queue sequence, and creates exactly one Task per occurrence key.
  5. Full CI runs Ruff lint/format, the complete pytest suite with PostgreSQL 16 enabled, and package build successfully on the exact reviewed PR head.
  6. No production source, migration, dependency, public API, Roadmap checkbox, task identifier/title/order, or later-phase scope changes are permitted for this test-only mission.
- Initial implementation commits: `33046b27879674f50165d15cd9dab68b824dea03` (SQLite timing/pressure/restart acceptance tests) and `92c69498cbda03e6094874772d6bcde6fdbbe80c` (PostgreSQL concurrent occurrence deduplication test). These are implementation commits, not acceptance/merge approval. Exact-head validation is pending.
- Freebuff remains validation-only: pull the exact branch head, verify clean tree and remote/target/HEAD equality, run the prescribed checks, and report raw evidence. Do not edit files, commit, push, alter Roadmap checkboxes, or merge.
- ChatGPT owns independent review, any in-scope test corrections, Git operations, and eventual Roadmap/state synchronization. No later Roadmap task is authorized until p4-tests is independently accepted and closed.


## 54. Phase 4 p4-tests — Accepted, Squash-Merged, Roadmap-Synchronized, and Phase 4 Closed (2026-12-23)

- Mission: official Roadmap task `p4-tests` — «تست زمان‌بندی، فشار، هم‌زمانی و بازیابی». Validated exact PR head: `2f27852d346dfc52c2c0146ab43d6a68d709bc39`.
- Independent review accepted the test additions and the narrowly scoped Dispatch correction required by the real PostgreSQL concurrency test. The correction uses `INSERT ... ON CONFLICT DO NOTHING ... RETURNING Task.task_id`; on conflict it retrieves the canonical Task by idempotency key, verifies the payload hash, and returns the existing Task. Queue admission uses the persisted Task ID and retains the strict pending-to-queued UPDATE row-count invariant. No schema, migration, dependency, or public API changes.
- Acceptance coverage includes deterministic minute-boundary/late-wakeup behavior; per-Schedule 60-occurrence pressure bounds and retained chronological backlog; SQLite close/reopen recovery with unique occurrence keys and monotonic queue sequence; and PostgreSQL concurrent duplicate Dispatch returning one canonical Task and persisting one idempotency record. Different-payload reuse of an idempotency key remains rejected.
- Exact-SHA Freebuff validation passed on `2f27852d346dfc52c2c0146ab43d6a68d709bc39`: `uv sync --locked`; Ruff format (83 files) and lint; full suite without PostgreSQL (123 passed, 1 skipped only because the PostgreSQL environment was unset); full suite against real PostgreSQL 16 (124 passed, 0 skipped); package build (sdist and wheel); and `git diff --check`. Working tree was clean and remote/target/HEAD matched.
- GitHub Actions CI for the exact reviewed head succeeded: run `51313279546`, quality job `158517689096`; Lint, formatting, tests, and package build all succeeded.
- PR #33 (`feature/p4-tests`) was changed from Draft to ready for review and squash-merged. GitHub confirmed merge success. Squash merge commit: `83e2d708009345d7dffbb2b6760be24e429dc808`.
- After merge, only the existing `p4-tests` checkbox was checked in the authoritative `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `899666d643bf0b622b264b690d1282b443025603`. The task inventory, identifiers, titles, order, phases, and scope were not changed. Progress is now 53/131 tasks; Phase 4 is 8/8. All Phase 4 tasks are complete.
- Phase 4 is formally closed. Per the user's explicit instruction, Agent work is paused at this boundary; do not start Phase 5 or any further Agent task unless the user explicitly resumes it. The next conversation priority is the Coin project, using the same sequential implementation/review/validation discipline.
- Freebuff remains validation-only. ChatGPT owns independent review, implementation, Git operations, and Roadmap/state synchronization.

## 55. Phase 5 p5-runtime — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-23)

- Mission: official Roadmap task `p5-runtime` — «ساخت Agent Runtime و قرارداد اجرای Task» only. PR #34: https://github.com/bagheri135/Agent/pull/34; validated exact head `7f8c1da4c84671b11846aa38b6e19a71a931a81d`; baseline main `21bffa3d0820796ea00a151b76b177cc3109650a`.
- Independent exact-SHA Freebuff validation passed all seven checks: `uv sync --locked`; `uv run ruff check .`; `uv run ruff format --check .` (86 files already formatted); focused runtime/dispatch tests (27 passed); full suite (132 passed, 1 skipped); `uv build` (sdist + wheel); and `git diff --check origin/main...HEAD`. Remote/target/HEAD matched, working tree clean, and Freebuff made no changes.
- GitHub Actions CI for the validated exact head completed successfully (CI run `51383367945`). The only initial validation issue was one Ruff formatting violation; ChatGPT corrected it in commit `7f8c1da4c84671b11846aa38b6e19a71a931a81d`, and the second exact-SHA validation passed completely.
- PR #34 was marked ready for review and squash-merged. Merge commit: `a61d586f58f9c09fa20eb5075a7db589a692ace0`.
- After merge, only the existing `p5-runtime` checkbox was checked in authoritative `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `fa858ab0dfe64d3d11393749b648e306aef3e449`. No task, identifier, title, order, phase, or scope was changed.
- p5-runtime is accepted, merged, Roadmap-synchronized, and closed. Phase 5 is now 1/8; overall Roadmap progress is 54/131. The next authorized task in strict Roadmap order is `p5-workers` — «مدیریت Worker، ظرفیت و چرخه عمر پردازش». No later Phase 5 task is authorized until p5-workers is independently accepted and closed.
- User explicitly resumed Agent work after Phase 4 closure. Freebuff remains validation-only; ChatGPT owns implementation, independent review, Git operations, and Roadmap/state synchronization.
## 56. Phase 5 p5-workers — Local Worker Management Submitted (2026-12-23)

- Mission: official Roadmap task `p5-workers` — «مدیریت Worker، ظرفیت و چرخه عمر پردازش» only. Baseline `main`: `0c20237da329e31e3db93b5198a8b69d094c4d06`; branch: `feature/p5-workers`.
- Implementation adds `src/agent/worker.py` with a local in-process `WorkerManager`. Each Worker gets a system-generated UUIDv4 `worker_id` (canonical lowercase, immutable, never reused). Capacity must be an integer from 1 to 1000. Lifecycle states are `starting`, `registering`, `ready`, `stopped`; only `starting -> registering -> ready -> stopped` transitions are allowed, and every other transition is rejected with `InvalidWorkerTransitionError`.
- `WorkerManager.assign(task_id)` assigns one Task to the first ready Worker with a free slot, reserves one capacity slot, calls the injected AgentRuntime `run(task_id)`, and releases the slot in a `finally` block whether the call returns or raises. A Worker never accepts work while not `ready` or while its capacity is exhausted; assignment without a Runtime or with no ready Worker with a free slot raises `WorkerUnavailableError` and reserves no slot.
- Adds focused tests in `tests/test_worker.py` (10 tests): capacity validation, lifecycle transitions, stop blocking new admissions, capacity exhaustion under a blocking Runtime, slot release after success, failure, and missing Task, first-ready-worker selection, and integration with the existing Task and AgentRuntime contracts.
- Adds `docs/architecture/worker.md` describing Worker responsibilities and boundaries, lifecycle states and transitions, capacity semantics, assignment and slot lifecycle, concurrency guarantees and limitations, and explicit non-goals and future task boundaries.
- Quality gates run locally: `uv sync --locked`; `uv run ruff check .`; `uv run ruff format --check .`; focused Worker/Runtime/Dispatch tests (37 passed); full suite (142 passed, 1 skipped; the skip is the PostgreSQL compatibility test because `AGENT_TEST_POSTGRES_URL` is unset); `uv build` (sdist + wheel); and `git diff --check origin/main...HEAD` (clean).
- Scope exclusions: heartbeat/liveness, lease expiry, timeout/cancellation, retry, durable Execution history/result persistence, crash recovery, graceful shutdown/drain, new database schema/migrations, dependencies, Roadmap checkbox changes, and task inventory changes.
- No official Roadmap checkbox has been changed. Independent technical review, exact-SHA Freebuff validation, and GitHub CI evidence are pending. Freebuff remains validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.

### Independent Review Finding and Corrective Follow-up (2026-12-23)

- ChatGPT reviewed PR #35 diff before assigning an independent validation target and found a race condition: concurrent calls to `WorkerManager.assign()` could both observe a free capacity slot before either reserved it, potentially exceeding the Worker capacity limit.
- Corrected on `feature/p5-workers`: WorkerManager now synchronizes Worker registration/lookup/listing, lifecycle transitions, capacity candidate selection and reservation, and slot release with a reentrant lock. Runtime execution occurs outside the lock.
- Added a deterministic barrier-based concurrency test with eight simultaneous admission attempts against capacity 1; exactly one call may enter the blocking Runtime, seven must be rejected, and capacity/task accounting must return to zero after release.
- Updated `docs/architecture/worker.md` to specify lock-protected atomic selection/reservation and synchronized release.
- Corrective commits: `ab9e038482c06098d79a24c655437d8544cbf3ea`, `bc923ebae6d22ae16d7d3cc44cec357d0a792aed`, `42ef9f1a2797db89cb5c3053a3ebc3bac5674fe8`, `b69ab5076ad6393d1fd17f47675f0528d760cfab`.
- Updated exact validation target: `b69ab5076ad6393d1fd17f47675f0528d760cfab`. Independent Freebuff validation is now pending on this exact SHA. PR remains Draft/open; Roadmap remains unchanged and `p5-workers` unchecked.


### Validation Failure and Deterministic Test Correction (2026-12-23)

- Freebuff's exact-SHA validation of `5cd8226d692d3c6df698ebd8b659fb44aae821b3` failed: Ruff format reported `tests/test_worker.py` needing reformatting, and the concurrency test failed because it asserted seven rejections before all competing threads had completed their admission attempts. Full suite: 142 passed, 1 failed, 1 skipped; package build and diff check passed.
- Corrected the test synchronization: rejected attempts are now protected by a Lock and signal an Event only after all seven expected rejections have been recorded; the main test waits for that Event before asserting. Added the missing Ruff-required blank line between tests.
- Correction commit: `5763e11c594bc21cc366a362e8f6167fa871abef`.
- New exact validation target: `5763e11c594bc21cc366a362e8f6167fa871abef`. Freebuff must pull and rerun the same validation gates against this SHA. No roadmap checkbox has changed; PR #35 remains open and unmerged.


### Second Concurrency-Test Failure and Corrective Revision (2026-12-23)

- Third-round exact-SHA validation on `4b1cb14eb5dc9fe3137aea1a27384b0457f3b963` again failed only in `test_concurrent_admission_never_exceeds_capacity`. Ruff lint/format, dependency sync, package build, and diff check passed; full suite was 142 passed, 1 failed, 1 skipped (PostgreSQL unavailable locally).
- Review of the actual test shows the assertion raced with the worker threads: after the first Runtime call signalled `entered`, the main test immediately asserted that seven other threads had already recorded rejection. The Event did not establish that those admission attempts had completed. The Runtime timeout traceback was secondary: the test failed before releasing the deliberately blocked Runtime.
- The WorkerManager already used an RLock around candidate selection and reservation. To make the invariant explicit and auditable, selection plus increment/add is now encapsulated in `_reserve_capacity(task_id)`, which performs the entire operation under the manager lock; Runtime execution remains outside the lock and slot release remains synchronized.
- Replaced the racy test assertion with a completion Event signalled only after all seven expected rejections are recorded, protected the rejection list with a Lock, and placed Runtime release/thread joins in a `finally` block so failures cannot strand blocked threads.
- Corrective commits: `8a79768c23aef80aa1b6f44f11b7cb30f7e96857` (atomic reservation helper) and `72c1c0f045375fc75d03b7660440f86c3080f8fc` (deterministic test synchronization).
- New exact validation target will be the subsequent commit that records this update in `PROJECT_STATE.md`. PR #35 remains Draft/open; the official Roadmap checkbox remains unchecked. No later task is authorized.


## 57. Phase 5 p5-workers — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-23)

- Mission: official Roadmap task `p5-workers` — «مدیریت Worker، ظرفیت و چرخه عمر پردازش» only. PR #35: https://github.com/bagheri135/Agent/pull/35; branch `feature/p5-workers`; exact validated head `0598659839d4477a4013f0ab0b720f164451533e`; baseline `main` `0c20237da329e31e3db93b5198a8b69d094c4d06`.
- Independent review covered the complete PR diff: local in-process WorkerManager, system-generated UUIDv4 identity, capacity validation (1..1000), lifecycle transition constraints, assignment and finally-based capacity release, synchronized manager operations, atomic capacity candidate selection/reservation, and Runtime invocation outside the lock. Documentation and tests were checked against the task's scope and architecture boundaries.
- The critical concurrent-admission race found during review was corrected. The deterministic barrier test launches eight simultaneous admission attempts against capacity 1, waits until all seven rejected attempts complete, and verifies exactly one Runtime admission, seven rejections, and correct capacity cleanup. Test cleanup releases the blocking Runtime and joins threads even on assertion failure.
- Exact-SHA Freebuff validation passed on `0598659839d4477a4013f0ab0b720f164451533e`: `uv sync --locked`; Ruff lint; Ruff format (89 files); focused Worker/Runtime/Dispatch tests (38 passed); full suite (143 passed, 1 skipped only because PostgreSQL environment `AGENT_TEST_POSTGRES_URL` was unset); `uv build` (sdist + wheel); and `git diff --check origin/main...HEAD`. The dedicated concurrency test passed (1 passed, 10 deselected). Remote/target/HEAD matched, tree clean, and Freebuff made no changes.
- GitHub Actions CI `quality` check on the exact validated SHA completed successfully. PR #35 was marked ready for review and squash-merged into `main`. Merge commit: `17846bf515e8ae796fe1d8befb00dd490b414643`.
- After merge, only the existing `p5-workers` checkbox was checked in authoritative `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `4d92535c177a7f11c9f3def8278d499932515dc1`. The Roadmap remains 131 tasks; 55 checked and 76 remaining (approximately 42%). Phase 5 is now 2/8. No task, identifier, title, order, phase, or scope was changed.
- Mission `p5-workers` is accepted, merged, Roadmap-synchronized, and closed. The next authorized task in strict Roadmap order is `p5-timeout` — «Timeout، Cancellation و محدودیت مدت اجرا». No later task is authorized until p5-timeout is independently accepted and closed.
- Freebuff remains validation-only. ChatGPT owns independent review, implementation, Git operations, and Roadmap/state synchronization.


## 58. Phase 5 p5-timeout — Cooperative Timeout and Cancellation Submitted (2026-12-23)

- Mission: official Roadmap task `p5-timeout` — «Timeout، Cancellation و محدودیت مدت اجرا» only. Baseline `main`: `447038e3c29d553eae43788f9dc399309a6805c1`; branch: `feature/p5-timeout`. Roadmap checkbox remains unchecked.
- Added `ExecutionContext` with monotonic deadline, cancellation Event, `check_cancelled()`, `cancel()`, and distinct `ExecutionTimeoutError` / `ExecutionCancelledError`.
- Runtime accepts optional positive `timeout_seconds` and external `cancellation_event`. Context-aware Handlers can implement `execute_with_context(input_document, context)` and poll cooperatively; legacy `execute()` remains compatible. Runtime returns distinct `timed_out` / `cancelled` result status and persists current Task model state as `failed` with no output.
- Added focused tests for deadline detection, external cancellation, Runtime timeout result/state, cancellation result, and invalid timeout. Updated runtime architecture contract and limitations.
- Critical documented limitation: Python in-process arbitrary code cannot be safely forcibly terminated. A Handler that does not poll the ExecutionContext may continue past deadline; Runtime can only observe timeout/cancellation after it returns. Hard cancellation requires future process isolation and is not claimed by this task.
- No Roadmap checkbox, schema, migration, dependency, or later task changed. Implementation and exact-SHA validation are pending independent review. Freebuff remains validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.

- Validation round 1 on `d1582b3f34d45b4e2fe68da12670aae7cedd49ba`: 143? No — reported 148 passed, 1 PostgreSQL skip; build and diff check passed, but Ruff lint/format failed and CI quality failed. Corrected import ordering/formatting and added explicit WorkerManager capacity-release-after-timeout integration coverage. New exact-SHA validation is pending; Roadmap remains unchanged.

- Follow-up correction commit `dd892d7`: corrected Ruff import ordering and stale Runtime docstring. Commit `e4bcfd4`: added WorkerManager integration coverage asserting capacity and task reservations are cleared after Runtime timeout. Commit `69e48ca`: added equivalent cancellation-path capacity-release coverage. The current validation target is the branch HEAD after these commits; lint/format/test/CI must be rerun on that exact SHA before acceptance.


### Independent Review Correction Before Acceptance (2026-12-23)

- Exact-SHA validation of `10cdd05869a5eb5457e4bfc8ec07584cd44b298c` passed all requested local gates and GitHub Actions CI (run `51450386831`, quality job success). Independent review confirmed the exact base and five-file scope.
- Review found stale documentation: the AgentRuntime class docstring and Runtime architecture non-goals still described timeout/cancellation as unimplemented; the architecture text also incorrectly attributed timeout configuration to `run()` instead of the Runtime constructor and did not clearly distinguish Runtime result statuses from persisted Task state.
- Corrected those inconsistencies on `feature/p5-timeout`. This is documentation/contract alignment only; no runtime behavior, Roadmap checkbox, schema, dependency, or task scope is changed.
- The prior validation does not cover the correction commit. A fresh exact-SHA validation and CI result are required before merge. PR #36 remains Draft/open and the Roadmap checkbox remains unchecked.


## 58. Phase 5 p5-timeout — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-23)

- Mission: official Roadmap task `p5-timeout` — «Timeout، Cancellation و محدودیت مدت اجرا» only. PR #36: https://github.com/bagheri135/Agent/pull/36; branch `feature/p5-timeout`; exact validated head `bd53212b1a816c89d12c0775249bd8596217e8e5`; baseline `main` `447038e3c29d553eae43788f9dc399309a6805c1`.
- Independent review verified the exact target SHA, merge base, expected five-file scope, cooperative timeout/cancellation implementation, Runtime result versus persisted Task status semantics, Worker capacity release, and corrected documentation. The implementation explicitly does not claim hard termination of arbitrary in-process Python; context-aware Handlers must poll cancellation, while legacy Handlers may continue until returning.
- Exact-SHA Freebuff validation passed on `bd53212b1a816c89d12c0775249bd8596217e8e5`: `uv sync --locked`; Ruff lint; Ruff format (91 files); focused Runtime/Worker/Dispatch tests (45 passed); full suite (150 passed, 1 skipped only because `AGENT_TEST_POSTGRES_URL` was unset); dedicated timeout/cancellation tests (7 passed, including Worker capacity release after both outcomes); `uv build` (sdist + wheel); and `git diff --check`. GitHub Actions CI run `51454325590` completed successfully on the exact target SHA. Freebuff made no changes.
- PR #36 was marked ready for review and squash-merged. Merge commit: `053cc5f5186e7eb8c0d11b408063abeb17c923a7`.
- After merge, only the existing `p5-timeout` checkbox was checked in authoritative `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `c3d2ce01da0d114b57d0f0c9ee664360cc3e7845`. The Roadmap remains 131 tasks; 56 checked and 75 remaining (approximately 43%). Phase 5 is now 3/8. No task, identifier, title, order, phase, or scope was changed.
- Mission `p5-timeout` is accepted, merged, Roadmap-synchronized, and closed. The next authorized task in strict Roadmap order is `p5-retry` — «Retry Policy، Backoff و طبقه‌بندی خطاها». No later task is authorized until p5-retry is independently accepted and closed.
- Freebuff remains validation-only. ChatGPT owns independent review, implementation, Git operations, and Roadmap/state synchronization.


## 59. Phase 5 p5-retry — Retry Policy and Error Classification Submitted (2026-12-23)

- Mission: official Roadmap task `p5-retry` — «Retry Policy، Backoff و طبقه‌بندی خطاها» only. Baseline `main`: `494b87206df5c91172d0cbf9583b89c5b22bfc3d`; branch: `feature/p5-retry`. The official Roadmap checkbox remains unchecked.
- Contract follows the existing Task domain model: `max_attempts` is total attempts including the first (1..10, default 3); exponential delay is `min(base * 2^(k-1), cap)`, with base 30 seconds, cap 600 seconds, and no jitter. The Task identity and immutable input are retained across retries.
- Added a closed error catalog: `timeout`, `temporary_unavailable`, and reserved `lease_expired` are retryable; cancellation, validation, unknown Handler, invalid output, and unclassified errors are non-retryable. Handlers must explicitly raise `RetryableTaskError` to identify a transient temporary-unavailability failure. Unknown errors fail closed.
- Runtime now increments attempts on claim, atomically allocates a fresh queue sequence and returns eligible failures to `queued` with UTC `next_attempt_at`, and finalizes exhausted/permanent failures as `failed`. It rejects direct execution before the retry due time. Dispatch queue listing excludes retries until due.
- Added tests for exponential backoff and cap, attempt exhaustion, due-time visibility/enforcement, timeout retryability, cancellation non-retryability, unknown Handler classification, and invalid output classification. Updated Runtime and Dispatch architecture contracts.
- Implementation commits: `fd1cf3d287b4f9b4c47fdc9c33ffac5f708fe177`, `6e0ba4a9ada8ba414c2b2c94abc8996183899f3d`, `44a63ab2b4902fde67ed5a7616ac0cda4a1baeb4`, `910d3fe705d6d2cd4dcf2bce60ef27a02b338648`, `0e497a5629a0a99a959bf7569ca671925b6121b0`, `a2ad4e19440487e0c5aac5e3c934c0cfc7a31044`, `165457e27c2e576c5ca4ec90b3d39a44ce56b91b`, `e3655c24abb4f3c8125de7a0823a3159436ce8a5`, `029b69979ba098952318a8b4788fe6376c995fb4`, `468616cd9e1f9d7858d1680b17c603f9f61eefb3`, `27d0ebc625e19e87267fa15b3ede9d9e103fffe4`, `a3526c74a0ef617f145b3c9398bbdca7e970a2b0`, `a1be2c3868512101fc369f166cdbdfa74020f06f`, `dab51204d94dfe6ebe16c1f18c4894a90e6d738d`, and `6575171146defc1f0f6b420eaf5886856e4aff07`.
- No schema, migration, dependency, later roadmap task, or official Roadmap checkbox was changed. Durable Execution/error history remains the separate `p5-results` scope.
- Independent review and exact-SHA Freebuff validation are pending. Follow-up commits also aligned the existing cooperative-timeout tests with the newly retryable timeout contract and asserted fresh queue-sequence allocation: `dad39e11637202045edd5f07ac89cfdfe191bea6` and `37cb548788cce39085918619b8cb97333a897e3c`. Final compatibility refinements preserve the existing RuntimeValidationError type for output validation and retain phase-aware retry classification: `76e2089c3f154a333ad3e4ff060416232a50e02c` and `7c1fee864f266da0f9fc8cca82bf0c5d481bbee2`. The first Freebuff validation found one E501 line-length issue and two Ruff-format files; all 51 focused tests, all 156 full-suite tests (one PostgreSQL integration skip because `AGENT_TEST_POSTGRES_URL` was unset), build, and diff check passed. ChatGPT corrected the long test signature and excess blank-line formatting in commits `66ecf90e00cf21a5359bcac1421a0dd49d226e63` and `ae92597279c812b4baf3d8b9f9d484f9ed138feb`. These formatting-only corrections require a fresh exact-SHA validation. Freebuff remains validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.


## 60. Phase 5 p5-retry — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-23)

- Mission: official Roadmap task `p5-retry` — «Retry Policy، Backoff و طبقه‌بندی خطاها» only. PR #37: https://github.com/bagheri135/Agent/pull/37; branch `feature/p5-retry`; exact validated head `f31350ee7061c04bc0e4f22e0ecf9c6e8ad8bcec`; baseline `main` `494b87206df5c91172d0cbf9583b89c5b22bfc3d`.
- Independent review accepted the retry implementation and its boundaries: total-attempt semantics, deterministic capped exponential backoff, closed fail-safe error classification, explicit Handler transient-error signaling, timeout retry versus non-retryable cancellation, atomic queue-sequence allocation, due-time enforcement in both Dispatch and Runtime, Task identity/input preservation, and Worker capacity release. The seven-file PR remained within Runtime/Dispatch implementation, tests, architecture documentation, and project-state tracking; no schema, migration, dependency, or later roadmap scope was added.
- Exact-SHA Freebuff validation passed on `f31350ee7061c04bc0e4f22e0ecf9c6e8ad8bcec`: `uv sync --locked`; `uv run ruff check .`; `uv run ruff format --check .` (91 files already formatted); focused Runtime/Timeout/Dispatch/Worker tests (51 passed); full suite (156 passed, 1 skipped only because PostgreSQL environment `AGENT_TEST_POSTGRES_URL` was unset); `uv build` (sdist + wheel); and `git diff --check origin/main...HEAD`. Freebuff confirmed the exact target/base/merge-base, matching HEAD, and clean working tree, and made no changes. GitHub Actions CI run `51464409010` completed successfully on the exact validated head SHA.
- PR #37 was marked ready for review and squash-merged. Merge commit: `9890a116fde12d52e8d5849bf6c2dd7d1e7b677b`.
- After merge, only the existing `p5-retry` checkbox was checked in authoritative `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `76e763fe20273e11001a216ea1e318a7744fa968`. The Roadmap remains 131 tasks; 57 checked and 74 remaining (approximately 44%). Phase 5 is now 4/8; 4 of 15 phases are closed. No task, identifier, title, order, phase, or scope was changed.
- Mission `p5-retry` is accepted, merged, Roadmap-synchronized, and closed. The next authorized task in strict Roadmap order is `p5-results` — «ذخیره ورودی، خروجی، نتیجه و زمان اجرای هر Task». No later Phase 5 task is authorized until `p5-results` is independently accepted and closed.
- Freebuff remains validation-only. ChatGPT owns independent review, implementation, Git operations, and Roadmap/state synchronization.



## 61. Phase 5 p5-results — Durable Execution History Implementation Submitted (2026-12-23)

- Authorized mission: official Roadmap task `p5-results` — «ذخیره ورودی، خروجی، نتیجه و زمان اجرای هر Task» only. Branch: `feature/p5-results`; starting `main` baseline: `641ea53bb1b0d1237d3cf69e8c712d3986024040`. The official Roadmap checkbox remains unchecked.
- Normative sources: ADR 0008 (persistent, append-only Execution attempt history), the Task and Execution contracts in `docs/architecture/domain-model.md`, Phase 5 acceptance criteria, and `docs/architecture/data-retention-and-recovery.md`.
- Added Alembic revision `0008_execution_history` and SQLAlchemy `Execution` model. Each claimed attempt receives a unique UUID, Task reference, unique attempt number, optional Worker UUID, UTC creation/start/finish timestamps, monotonic active duration in milliseconds, and exactly one terminal result or safe error summary. Constraints enforce unique Task/attempt identity, at most one active Execution per Task, non-negative duration, timestamp order, and valid outcome shape. ORM guards reject updates to final outcomes and deletion of Execution history.
- Runtime now creates/finalizes an Execution in the same caller-owned transaction as the Task claim and terminal/retry transition. Successful results are stored on both Execution and the final Task output; failed attempts store generic, non-sensitive error summaries; cancellation is recorded as a distinct cancelled Execution with cancellation metadata. Each retry creates a new Execution attempt. WorkerManager passes its Worker UUID into Runtime so the attempt stores the Worker reference; direct Runtime calls without a Worker leave that reference null.
- The immutable Task input remains the durable input source shared by all attempts; it is not redundantly copied into Execution rows. Task input remains capped at 256 KiB and Task/Execution output is aligned with the normative 1 MiB output limit. Added tests for success/failure/retry/timeout/cancellation persistence, error redaction, attempt numbering, Worker identity, append-only outcomes, migration upgrade/downgrade, and output-size boundaries.
- Added `docs/architecture/execution-history.md` and aligned Runtime, Worker, Alembic, and PostgreSQL architecture documentation. No API, logging backend, artifact store, durable Worker lease, crash recovery, or retention deletion workflow was added; those remain outside this mission.
- Implementation and exact-SHA validation are pending independent review. No official Roadmap checkbox has changed. Freebuff remains validation-only; ChatGPT owns implementation, independent review, Git operations, and Roadmap/state synchronization.

- Round-1 exact-SHA validation was rejected: Ruff format reported 5 files requiring formatting; focused/full suites each reported 20 failures, 24 focused passes, 139 full-suite passes, and 1 PostgreSQL skip; `git diff --check` found trailing whitespace in `docs/architecture/alembic-migrations.md`. The repeated SQLite failure was traced to `Execution.error_document` using SQLAlchemy JSON's default `None` serialization (JSON `null`) while the outcome constraint requires SQL NULL for running/succeeded/cancelled rows.
- Corrected both the ORM mapping and revision 0008 column to `JSON(none_as_null=True)` / `sa.JSON(none_as_null=True)`, so absent error documents are represented as SQL NULL consistently. Rebuilt the migration architecture document to remove trailing whitespace and restore paragraph separation. These changes are not yet runtime-validated; the five Ruff formatting diffs still need exact identification and correction before round-2 validation.


- Ruff-format corrections applied by ChatGPT after Freebuff's read-only diagnostic on target `9153a1e8e92a10ba0cd90f437a38cff9f17c0c18`: collapsed the two migration declarations, the Execution unique constraint in the ORM model, the Runtime UUID-validation raise, the two retry-history assertions, both Worker test-double `run()` signatures, and the Worker Execution query into Ruff's single-line layout. These are formatting-only changes; behavior and task scope are unchanged. Exact-SHA round-2 validation is now required. The `p5-results` Roadmap checkbox remains unchecked and PR #38 remains Draft/open pending validation and independent review.


- Round-2 exact-SHA validation on `aa1458d42f4ce7cd9151712982a4120038e0e760`: focused tests passed (44 passed, 1 skipped), full suite passed (159 passed, 1 skipped), and `uv build` / `git diff --check` passed. Ruff check reported E501 in the retry-history assertion and Worker Execution query; Ruff format reported 4 files. ChatGPT applied the formatter's exact multiline layout in `tests/test_runtime.py` and `tests/test_worker.py`, and corrected the ORM mapped_column/event function layouts in `src/agent/db/models.py` plus Runtime signature/ternary layout in `src/agent/runtime.py`. This is formatting/lint remediation only; no task behavior or scope changed. Round-3 exact-SHA validation is pending; p5-results Roadmap checkbox remains unchecked and PR #38 remains Draft/open.


- Round-3 exact-SHA validation on `2d25b2d492b809cdb07aae64dbdbab039e291818`: dependency sync, focused tests (44 passed, 1 skipped), full suite (159 passed, 1 skipped), build, and diff check passed. Ruff check still found two E501 lines in the Execution.error_document mapping and Runtime worker UUID normalization; Ruff format reported four files. The PostgreSQL compatibility test remained skipped because `AGENT_TEST_POSTGRES_URL` was unset. No files or commits were made by Freebuff.
- ChatGPT applied the formatter-compatible and line-length-safe corrections: split the Execution.error_document mapped_column declaration; expanded Runtime worker UUID normalization into Ruff's multiline conditional layout; introduced a short `expected_kind` variable and kept the retry-history assertion formatter-compliant; and restored the Worker Execution query to Ruff's single-line layout. These changes are formatting/test-expression refactoring only and do not alter runtime behavior or task scope. A fresh round-4 exact-SHA validation is required; PR #38 remains Draft/open and the official `p5-results` checkbox remains unchecked.


- Round-4 exact-SHA validation on `044c8098196c577d271af45d5a67e82e3cea4dda`: dependency sync and Ruff check passed; focused tests passed (44 passed, 1 skipped), full suite passed (159 passed, 1 skipped), build and diff check passed. Ruff format check reported only one formatting difference in the retry-history assertion in `tests/test_runtime.py`; PostgreSQL compatibility remained skipped because `AGENT_TEST_POSTGRES_URL` was unset. No files or commits were made by Freebuff.
- ChatGPT applied the single-line assertion layout requested by Ruff in `tests/test_runtime.py`. This is formatting-only and leaves test semantics unchanged. Round-5 exact-SHA validation is required; PR #38 remains Draft/open and the official `p5-results` Roadmap checkbox remains unchecked.


## 62. Phase 5 p5-results — Accepted, Merged, and Roadmap-Synchronized (2026-12-23)

- Official Roadmap task: `p5-results` — «ذخیره ورودی، خروجی، نتیجه و زمان اجرای هر Task». Independent review accepted the implementation at exact head SHA `ab8de4a372c1aa698f9c4c231a0a5d212ffd582e`; no blocking findings were identified.
- PR #38 was marked ready and merged into `main` using a merge commit. PR: https://github.com/bagheri135/Agent/pull/38. Merge commit: `6545c07e2b378f87e79e4ed4562e24485e1ab9dd`.
- Exact-SHA Freebuff round-5 validation: `uv sync --locked`, `ruff check .`, `ruff format --check .`, focused tests (44 passed, 1 skipped), full suite (159 passed, 1 skipped), `uv build`, and `git diff --check origin/main...HEAD` all passed. Freebuff made no file changes or commits.
- GitHub Actions CI run `51489986497` completed successfully on the exact PR head. Its workflow provisions PostgreSQL 16, configures `AGENT_TEST_POSTGRES_URL`, installs the pinned psycopg driver, and runs the full test suite; the PostgreSQL compatibility test was therefore exercised successfully in CI even though the local Freebuff run skipped it due to an unset local URL.
- Independent review covered the Execution ORM model and migration 0008, Task/Execution constraints, atomic Runtime persistence, retry and cancellation outcomes, error redaction, output limits, Worker identity propagation, and architecture/retention documentation. No blocking defects were found. ORM-level append-only guards are the implemented boundary; database-level triggers are not part of this task.
- After merge, only the existing `p5-results` checkbox was checked in authoritative `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `c72fdded9742f9ccc1906a90faaee2cfee6565ce`. The Roadmap remains 131 tasks; 58 checked and 73 remaining (approximately 44%). Phase 5 is now 5/8; 4 of 15 phases are closed. No task, identifier, title, order, phase, or scope was changed.
- Mission `p5-results` is accepted, merged, Roadmap-synchronized, and closed. The next authorized task in strict Roadmap order is `p5-crash` — «بازیابی Worker و رفتار پس از Crash». Do not begin `p5-shutdown` or `p5-tests` until `p5-crash` is independently accepted and closed.
- Freebuff remains validation-only. ChatGPT owns independent review, implementation, Git operations, and Roadmap/state synchronization.


## 63. Phase 5 p5-crash — Transactional Worker Crash Recovery Submitted (2026-12-24)

- Authorized Roadmap task: `p5-crash` — «بازیابی Worker و رفتار پس از Crash» only. Branch `feature/p5-crash`; baseline `main` / branch start `9457808dcf5f703935717ca28fcbffa8d857a14d`. Official Roadmap checkbox remains unchecked.
- Architecture decision: the existing synchronous local Runtime performs Task claim, attempt increment, running Execution creation, Handler invocation, and final Task/Execution update in one caller-owned SQL transaction. Abrupt process death before commit causes the database unit of work to roll back atomically; the Task remains queued and can be claimed by a new process/Worker. After commit, the durable final outcome is authoritative. A separate durable Worker registry, heartbeat/lease scheduler, and multi-process fencing layer are not required for this local transaction-based crash-recovery contract and would expand the task into distributed Worker architecture.
- Added an integration test that simulates abrupt Worker process termination using `SystemExit` (not caught by Runtime's normal `Exception` handler), asserts transaction rollback restores the queued Task and attempt count and leaves no committed running Execution, then runs the Task successfully through a fresh Runtime/Worker UUID.
- Explicit recovery guarantee: database state is atomic; Handler side effects external to the DB are not rolled back. Execution is at-least-once across crash boundaries, so side-effecting Task types must be idempotent or use an idempotency key. Exactly-once external effects are not claimed.
- Updated Worker, Runtime, and Execution-history architecture docs with the recovery contract, boundaries, and evidence. No schema/migration, dependency, API, heartbeat, lease, distributed Worker, graceful shutdown, Roadmap task/order/title, or Roadmap checkbox was changed.
- Implementation is submitted for exact-SHA validation and independent review. Freebuff is validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.


## 64. Phase 5 p5-crash — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-24)

- Official Roadmap task: `p5-crash` — «بازیابی Worker و رفتار پس از Crash». PR #39: https://github.com/bagheri135/Agent/pull/39; branch `feature/p5-crash`; exact validated head `06226d0dd7ced43480923d83a3ae004dab4b9d8c`; base `9457808dcf5f703935717ca28fcbffa8d857a14d`.
- Independent review accepted the five-file scope and transaction-based crash recovery contract. Crash before caller transaction commit rolls back the Task claim, attempt count, and transient running Execution; a fresh Runtime/Worker can safely reclaim. Committed final outcomes remain authoritative.
- Exact-SHA Freebuff round 2 passed: `uv sync --locked`, Ruff check, Ruff format (93 files), focused Runtime suite (19 passed), full suite (160 passed, 1 skipped locally because `AGENT_TEST_POSTGRES_URL` was unset), `uv build`, `git diff --check`, and dedicated crash recovery test (1 passed). Freebuff made no changes.
- GitHub Actions CI run `51531840120` completed successfully on exact PR head `06226d0dd7ced43480923d83a3ae004dab4b9d8c`; CI provisions PostgreSQL and covers the DB integration path.
- PR #39 was marked ready and squash-merged. Merge commit: `d6f353c8fc7dbcc8895d170f429e2ef5f52c4b1e`.
- After merge, only the existing `p5-crash` checkbox was checked in the authoritative `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `127eadc20795eb0c366081a6bf48c8b53dc1933c`. Roadmap remains 131 items; 59 complete, 72 remaining (about 45%); Phase 5 is 6/8; 4 of 15 phases are closed. No Roadmap item, title, order, phase, or acceptance criterion was changed.
- Crash recovery provides atomic database state, not rollback of external Handler side effects. Delivery across crash boundaries is at-least-once; side-effecting task types require idempotency/idempotency keys. Exactly-once external effects are not claimed. No heartbeat, lease, distributed fencing, migration, API, dependency, or graceful-shutdown behavior was added.
- Mission `p5-crash` is accepted, merged, Roadmap-synchronized, and closed. The next authorized task in strict Roadmap order is `p5-shutdown` — «خاموش‌سازی ایمن و Drain کردن صف اجرا». Do not begin `p5-tests` or later work until p5-shutdown is independently accepted and closed.
- Freebuff remains validation-only. ChatGPT owns implementation, independent review, Git operations, and Roadmap/state synchronization.


## 65. Phase 5 p5-shutdown — Graceful Worker Shutdown and Drain Submitted (2026-12-24)

- Authorized Roadmap task: `p5-shutdown` — «خاموش‌سازی ایمن و Drain کردن صف اجرا» only. Branch `feature/p5-shutdown`; baseline `main` `b87c35c6745b6d41094b8082770762c126e14036`, after p5-crash merge and Roadmap/State synchronization. Official checkbox remains unchecked.
- Added Worker lifecycle state `draining` and transition `ready -> draining -> stopped`. Shutdown disables new assignment admission under the manager condition lock, waits for active Runtime assignments to release slots, and transitions to stopped only after `occupied == 0`.
- `stop_worker(worker_id, timeout=30.0)` supports bounded wait; timeout raises `WorkerDrainTimeoutError` and intentionally leaves Worker in `draining`, preventing new work. Calling again resumes waiting; `timeout=None` supports an unbounded wait. Runtime slot release notifies drain waiters.
- Added tests for drain timeout/no-new-assignment behavior and successful stop after active work returns. Updated Worker architecture documentation with lifecycle, timeout, and in-process cooperative limitations.
- No force-kill guarantee, durable shutdown state, OS signal handling, multi-process orchestration, schema, dependency, API service, or later Roadmap item is included. A Handler that never returns cannot be forcibly terminated by this in-process drain.
- Implementation submitted for exact-SHA Freebuff validation and independent review; Roadmap checkbox remains unchecked. Freebuff remains validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/state synchronization.


## 66. Phase 5 p5-shutdown — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-24)

- Official Roadmap task: `p5-shutdown` — «خاموش‌سازی ایمن و Drain کردن صف اجرا». PR #40: https://github.com/bagheri135/Agent/pull/40; branch `feature/p5-shutdown`; validated head `4c1ad817479377e5355a424a9464b36f604c5bec`; base `b87c35c6745b6d41094b8082770762c126e14036`.
- Independent review accepted the exact four-file scope and graceful shutdown contract. The Worker transitions `ready -> draining -> stopped`; draining rejects new assignments, existing Runtime calls complete, and assignment release signals drain waiters. Timeout leaves the Worker draining; repeated stop resumes the wait. The implementation is cooperative and does not forcibly terminate a Handler that never returns.
- Exact-SHA Freebuff round 6 passed all seven commands: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, focused Worker tests (13 passed), full suite (162 passed, 0 failed, 1 skipped), `uv build`, and `git diff --check origin/main...HEAD`. The local PostgreSQL-dependent test was skipped because `AGENT_TEST_POSTGRES_URL` was unset; this limitation is explicit and is not reported as a pass.
- GitHub Actions CI run `51543403026` completed successfully on the exact PR head `4c1ad817479377e5355a424a9464b36f604c5bec`; its `quality` check concluded `success`.
- PR #40 was marked ready and squash-merged. Merge commit: `ff4d806b9400e23d19d73247886918c77de8c2ab`.
- After merge, only the existing `p5-shutdown` checkbox was checked in `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `6a050f5e36e4729454db30ed372cf7a88d5eb838`. Counts: 131 tasks, 60 checked, 71 remaining; Phase 5 7/8; 4 of 15 phases closed. No Roadmap task, title, order, phase, acceptance criterion, or scope was changed.
- Mission `p5-shutdown` is accepted, merged, Roadmap-synchronized, and closed. The next and final Phase 5 task in strict Roadmap order is `p5-tests` — «تست‌های Runtime، شکست، Retry و بازیابی». It is now authorized as the only next task.
- Freebuff remains validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/State synchronization.


## 67. Phase 5 p5-tests — Accepted, Squash-Merged, Roadmap-Synchronized, and Phase 5 Closed (2026-12-24)

- Official Roadmap task: `p5-tests` — «تست‌های Runtime، شکست، Retry و بازیابی». PR #41: https://github.com/bagheri135/Agent/pull/41; branch `feature/p5-tests`; validated head `dfebd85b0ff0f2f3c9cb1a69e9c91cf19d390f9c`; base `524ac9ed3ad5cb69ee7e3c7c6208eb2533879854`.
- Independent review accepted the one-file scope: `tests/test_phase5_acceptance.py` only, with 149 added lines and no production changes. The test exercises Dispatch → Worker → Runtime, retryable failure, persisted retry scheduling and not-before enforcement, successful second attempt, Worker capacity release, and durable per-attempt Execution history.
- Existing tests provide coverage for Runtime success/failure and result persistence; error classification; retry/backoff and maximum attempts; timeout/cancellation; Worker capacity/concurrency; process-crash recovery; and graceful shutdown/drain.
- Exact-SHA Freebuff validation passed all eight commands: `uv sync --locked`, `ruff check .`, `ruff format --check .`, focused acceptance test (1 passed), focused related tests (57 passed, 1 skipped), full suite (163 passed, 0 failed, 1 skipped), `uv build`, and `git diff --check origin/main...HEAD`. The single PostgreSQL integration test was skipped because `AGENT_TEST_POSTGRES_URL` was unset; this limitation remains explicit.
- GitHub Actions CI run `51547539235` on exact PR head `dfebd85b0ff0f2f3c9cb1a69e9c91cf19d390f9c` completed successfully; check `quality` concluded `success`.
- PR #41 was marked ready and squash-merged. Merge commit: `8b22b038fdb37e60b9b323e85765a940ecf63d5e`.
- After merge, only the existing `p5-tests` checkbox was checked in `docs/roadmap/Agent_Roadmap.html`. Roadmap sync commit: `cdc408f591915067671a8c0aa02f77f1895b91c0`. Final counts: 131 tasks, 61 checked, 70 remaining; Phase 5 8/8; 5 of 15 phases closed. Phase 5 is formally closed.
- Next authorized task in strict Roadmap order: Phase 6, `p6-tools`. No later item is authorized until it is independently accepted and synchronized.
- Freebuff remains validation-only. ChatGPT owns implementation, review, Git operations, and Roadmap/State synchronization.


## 68. Phase 6 p6-tools — Implementation Prepared for Independent Validation (2026-12-24)

- Official Roadmap task: `p6-tools` — «تعریف Tool Registry و قرارداد ابزارهای مجاز». PR #42, branch `feature/p6-tools`, based on main `878e9d5ea9b2210b8f57394f2a10fc5380bc1227`.
- Added `src/agent/tool_registry.py`: immutable versioned Tool descriptors, trusted-core namespace enforcement, required permission declarations, operation classification, exact-version lookup, duplicate rejection, deterministic metadata listing, and fail-closed validation. The registry exposes metadata only; it has no invocation method.
- Added `tests/test_tool_registry.py` and `docs/architecture/tool-registry.md` describing the contract and security boundary.
- No plugin loader, dynamic import, third-party execution, permission grant/evaluation, human approval, audit storage, secrets handling, filesystem/network enforcement, sandbox, database migration, dependency, API endpoint, or configuration key is introduced. These remain separate ordered tasks.
- Only trusted `core.*` Tools can register. Every Tool must declare a non-empty unique permission identifier set. Declarations are not grants. Prohibited operations cannot be registered as executable Tools. Unknown Tool IDs and versions fail closed.
- The implementation remains unaccepted pending exact-SHA Freebuff validation, independent review, and CI. The official `p6-tools` checkbox remains unchecked.
- Freebuff is validation-only; ChatGPT owns implementation, review, Git operations, and Roadmap/State synchronization.


## 69. Phase 6 p6-tools — Accepted, Merged, and Roadmap-Synchronized (2026-12-24)

- Official Roadmap task: `p6-tools` — «تعریف Tool Registry و قرارداد ابزارهای مجاز». PR #42, branch `feature/p6-tools`.
- Exact validated PR head: `1585c90f32a6d2182fb973826906f47c525ce965`; base and merge-base: `878e9d5ea9b2210b8f57394f2a10fc5380bc1227`.
- Freebuff exact-SHA validation passed all eight gates: locked dependency sync, Ruff lint, Ruff format check, focused Tool Registry tests (15 passed), related runtime/dispatch/worker tests (50 passed), full suite (178 passed, 0 failed, 1 skipped), package build, and diff whitespace check. The single skip was PostgreSQL integration because `AGENT_TEST_POSTGRES_URL` was not configured.
- GitHub Actions CI run `51581254617` on the exact PR head completed successfully; the quality job passed.
- Independent review accepted the implementation and scope. Security note retained: `core.*` is an identifier convention, not handler provenance; Registry access must remain limited to trusted core wiring. Third-party Plugin execution remains disabled under ADR 0007 pending tested OS-level isolation.
- PR #42 was marked ready and squash-merged. Merge commit: `962bf12afbc6dbadcb4aad441597a3ac8d52ce35`.
- Only the existing `p6-tools` checkbox was checked in `docs/roadmap/Agent_Roadmap.html`. Roadmap synchronization commit: `060a219c56775331160ec9ff264b39c522160cba`. Final counts: 131 tasks, 62 checked, 69 remaining; Phase 6 is 1/8; 5 of 15 phases are closed. No task, title, order, phase, or acceptance criterion changed.
- `p6-tools` is formally closed. The next and only authorized task in strict Roadmap order is Phase 6 `p6-permissions`. No later task may begin before it is independently accepted, merged, Roadmap-synchronized, and State-synchronized.
- Freebuff remains validation-only. ChatGPT owns implementation, review, Git operations, and Roadmap/State synchronization.


## 70. Phase 6 p6-permissions — Accepted and Merged (2026-12-26)

- Official Roadmap task: `p6-permissions` — «طراحی Permission Model با اصل حداقل دسترسی». Branch `feature/p6-permissions`; base SHA: `83416a3cb21d7a51ebba52b1c773d5dbc8c0bef8`.
- Implementation commit: `14ddb28b1e10a34637237d5dca72e67db2c98e96`; security correction rejecting grants before activation: `17323adcdd58a358ced3021c48583ac6280f555a`.
- Subsequent source/style corrections: `c837df19b2bd8b2f9866f9d4e094614d6505bcab`, `8ba506fa858efb5acb104d33b4ddadcef46be58f`, `1cbacbd6d40ea7102540d94d7376935807d9f5ee`, `01517bcdb0d52f774d4253bc40cfe7ab424fd4ed`, and `ce1996d0af02df2dbccba2ab065785124c460e7b`. Historical State-only commits are retained in Git history.
- Added `src/agent/permissions.py`: immutable permission definitions, exact non-wildcard scopes, explicit Agent-bound grants with distinct grantor/source/reason/time bounds, declaration metadata, explicit allow-list policy, deterministic injected-time evaluation, structured fail-closed decisions, and ToolDescriptor requirement evaluation without Handler access.
- Added `tests/test_permissions.py` and `docs/architecture/permission-model.md`. The implementation is an in-memory authorization model only; it does not persist/administer grants, authenticate grantors, implement human approval or audit storage, enforce filesystem/network access, or execute Tools.
- No existing Tool Registry/runtime/worker/dispatch code, security model, domain model, ADR, dependency, configuration, or API was changed. After merge, only the existing `p6-permissions` checkbox in the canonical Roadmap was checked; no task/title/order/phase/acceptance criterion was changed.
- Exact-SHA Freebuff validation first passed at implementation target `5d0b3cd755b588f3819faacb95a37d00d6d2353e`; round-eight validation also passed on final PR head `3d25d986cd0092d7915186eb0c4368088cfabd95`: `uv sync --locked`, Ruff check/format, focused tests (22 + 15 + 50 passed), full suite (200 passed, 1 skipped), package build, and diff check. The PostgreSQL compatibility test was skipped because `AGENT_TEST_POSTGRES_URL` was not configured.
- GitHub Actions CI run `51866167241` completed successfully on the exact validated PR head `3d25d986cd0092d7915186eb0c4368088cfabd95` (quality job: lint, format, tests, package build).
- PR #43 was marked ready and squash-merged. Merge commit: `afc7444ceacf33e7bc57ddf2de55d95e32b10655`. The only Roadmap synchronization change was checking existing task `p6-permissions`; synchronization commit: `10d83d8a20c25f9b8d1fa9f9ec9637b964be905b`. Roadmap totals are 131 tasks, 63 checked, 68 remaining; Phase 6 is 2/8. The next and only authorized task is `p6-secrets`.
- Third-party Plugin execution remains disabled under ADR 0007 until enforceable OS-level isolation is implemented and tested. Freebuff remains validation-only; ChatGPT owns implementation, independent review, Git operations, and Roadmap/State synchronization.


## 71. Phase 6 p6-secrets — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-26)

- Official Roadmap task: `p6-secrets` — «مدیریت امن Secrets و جلوگیری از ثبت آن‌ها در Log». PR #44: https://github.com/bagheri135/Agent/pull/44; branch `feature/p6-secrets`; base SHA: `69a40086a76a1d7318c2c58b51e4f5dac882ed0c`; final validated head: `89c2b1a1d247039d32f4093ef1697f6f89947db7`; squash merge commit: `b257084d4ac7145b31b7d0aa66c9c7f4bee94d65`.
- Implemented `SecretRef`, synchronous `SecretStore`, approved native OS credential-store backends with fail-closed behavior, explicit test-only in-memory injection, central recursive redaction, known-secret tracking, Recovery logger redaction, and strict redaction at the existing Task, Schedule, Execution, and AgentConfig persistence boundaries. Added `keyring>=25.0,<26.0` and updated `uv.lock`.
- The final independent review caught and required correction of an Authorization-header bypass in which ordinary-prose exemptions could leave short credential values unredacted. Final head adds an explicit Authorization/Proxy-Authorization header pass before generic Bearer/Basic prose exemptions. Regression tests verify short and prose-word credentials are redacted and strict mode raises `SensitiveDataError`, while ordinary prose remains unchanged.
- Final exact-head validation: `uv sync --locked`; `uv run ruff check .`; `uv run ruff format --check .`; `uv run pytest` (272 passed, 1 skipped); `uv build`; `git diff --check`. GitHub Actions CI run `51876740656` succeeded on exact head `89c2b1a1d247039d32f4093ef1697f6f89947db7`; quality job lint, format, tests, and package build all succeeded. Local Windows Credential Locker integration test passed; native Linux Secret Service test skipped because the CI environment had no Secret Service daemon.
- Scope remained bounded: no Secret table or migration, Event/Message persistence, Tool/Plugin secret-delivery wiring, approval, audit, filesystem/network enforcement, sandbox, backup encryption, or export/import was added.
- PR #44 was independently reviewed and squash-merged. Only the existing `p6-secrets` checkbox was checked in `docs/roadmap/Agent_Roadmap.html`; Roadmap synchronization commit: `c2496bef9385e673a31fbab654941e807971635e`. Totals: 131 tasks, 64 checked, 67 remaining; Phase 6 is 3/8; 5 of 15 phases are closed. No Roadmap task, title, order, phase, or acceptance criterion changed.
- `p6-secrets` is formally closed. The next and only authorized task in strict Roadmap order is Phase 6 `p6-filesystem`. Freebuff remains validation-only; ChatGPT owns independent review, Git operations, and Roadmap/State synchronization.


## 72. Phase 6 p6-filesystem — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-26)

- Official Roadmap task: `p6-filesystem` — «محدودسازی دسترسی فایل و مسیرهای مجاز». PR #45: https://github.com/bagheri135/Agent/pull/45; branch `feature/p6-filesystem`; base SHA and merge-base: `569f8d2480f93432a01c094ef5f661c0c425c7a9`; final validated PR head: `0c084f668c9cbbc82f037b515634a0b5f7526688`; squash merge commit: `2f0949bdab5d6da7e55df569aedd94292f6f6e70`.
- Added `src/agent/filesystem.py` with immutable configured roots and a controlled `FilesystemGateway` exposing only `read_file`, `list_directory`, `write_file`, and single-level `create_directory`. Every operation independently uses the existing Permission Model with exact `filesystem.read`, `filesystem.list`, `filesystem.write`, or `filesystem.mkdir` permission and exact `filesystem_root` scope. Authorization and path handling fail closed.
- Path validation rejects absolute, drive-relative, UNC, traversal, malformed, and host-path escape attempts. POSIX operations use descriptor-relative traversal with no-follow checks, regular-file verification, root device/inode identity verification, deterministic directory listing, and safe error types that do not disclose host paths. Only configured roots are reachable; no delete, recursive delete, move/rename, symlink creation, shell/process access, Tool/Plugin wiring, or arbitrary host filesystem API was introduced.
- Added `tests/test_filesystem.py` and `docs/architecture/filesystem-security.md`. The documentation explicitly distinguishes this API-level access gateway from an OS sandbox. Windows/platforms lacking required descriptor-relative primitives fail closed rather than falling back to weaker path-based operations. Hard-link overwrite protection rejects observed multi-link targets, but the link-count check and truncation are not atomic; a sufficiently privileged hostile concurrent local process may race them. The gateway does not claim complete protection against hostile local filesystem mutation.
- Exact-SHA validation report on `0c084f668c9cbbc82f037b515634a0b5f7526688`: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest` (331 passed, 24 skipped), `uv build`, and `git diff --check` all passed on Windows. The 23 filesystem skips were platform/privilege-specific (descriptor-relative operations, symlink creation without privilege, FIFO, and AF_UNIX socket); one other existing skip remained. Linux Docker Python 3.12 filesystem tests: 80 passed, 2 platform-specific skips. All five critical Linux regression tests for intermediate directory replacement, real-directory root-parent replacement, root identity mismatch, symlink replacement, and hard-linked overwrite rejection executed and passed with none skipped.
- GitHub Actions CI run `51880204276` completed successfully on the exact validated PR head `0c084f668c9cbbc82f037b515634a0b5f7526688`. Independent review verified the exact base/merge-base, five commits ahead and zero behind, exactly the three authorized changed files, and closure of the identified root traversal/identity and hard-link documentation review issues.
- PR #45 was squash-merged; merge commit: `2f0949bdab5d6da7e55df569aedd94292f6f6e70`. Only the existing `p6-filesystem` checkbox was checked in the canonical `docs/roadmap/Agent_Roadmap.html`; Roadmap synchronization commit: `fad8f66863bed28e3213218f4450c81146ffa426`. Totals: 131 tasks, 65 checked, 66 remaining; Phase 6 is 4/8; 5 of 15 phases are closed. No task, title, order, phase, or acceptance criterion was added or changed.
- `p6-filesystem` is formally closed. The next and only authorized task in strict Roadmap order is Phase 6 `p6-network`. It may begin only after this closure is recorded and the next task is explicitly scoped/authorized. Freebuff remains validation-only; ChatGPT owns independent review, Git operations, and Roadmap/State synchronization.


## 73. Phase 6 p6-network — Accepted, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-26)

- Official Roadmap task: `p6-network` — «سیاست کنترل دسترسی شبکه و مقصدهای مجاز». PR #46: https://github.com/bagheri135/Agent/pull/46; branch `feature/p6-network`; base and merge-base: `295d94dcbf9347d5b7a28d14c11a48a6ff2095c5`; final validated PR head: `fc606d213597ba8297bfa5d9e867dcc2a38f199b`; squash merge commit: `8c3b1fc07cd4c3d07ba663b770c71cc867e8ddd4`.
- Implemented `src/agent/network.py` as a fail-closed application-level Network Access Policy Gateway. It enforces exact HTTPS destination allowlisting and Agent-bound `network.connect` permission on the exact `network_destination` origin, resolves DNS only after authorization, rejects unsafe/mixed DNS answers, and returns an immutable `AuthorizedNetworkTarget` with pinned validated IP addresses and canonical TLS hostname.
- Independent review required and verified two security corrections: default DNS lookup uses an absolute root-dot-qualified name to prevent resolver search-suffix/ndots substitution while preserving canonical hostname for authorization and TLS; IPv4-mapped IPv6 addresses are classified directly by their embedded IPv4 address. Direct target construction enforces the same address safety invariant.
- Explicit boundary: this is application-level authorization and destination validation, not an OS firewall or sandbox. No HTTP/TCP/UDP transport, socket connection, proxy, redirect handling, Tool/Plugin integration, database, migration, or dependency change was introduced. Future transport must use only pinned addresses, preserve TLS hostname, avoid re-resolution, and reauthorize every redirect.
- Exact-SHA validation on `fc606d213597ba8297bfa5d9e867dcc2a38f199b`: `uv sync --locked`, Ruff lint, Ruff format check, network tests (342 passed), full suite (673 passed, 24 skipped), `uv build`, and `git diff --check` all succeeded on Windows. Linux Docker Python 3.12 network tests: 342 passed. All 24 skips were pre-existing platform/environment-specific filesystem and PostgreSQL tests; no network tests were skipped. Tests used fake resolvers or monkeypatched `socket.getaddrinfo`; no external DNS/network requests were made.
- GitHub Actions CI run `51898345319` completed successfully on the exact validated PR head. Independent GitHub review confirmed PR #46 was open and mergeable at the exact head, the required base SHA, and only the three authorized changed files: `src/agent/network.py`, `tests/test_network.py`, and `docs/architecture/network-security.md`.
- PR #46 was squash-merged. Merge commit: `8c3b1fc07cd4c3d07ba663b770c71cc867e8ddd4`. Only the existing `p6-network` checkbox was checked in the canonical `docs/roadmap/Agent_Roadmap.html`; Roadmap synchronization commit: `c20d066e40d76c60fcc8ad2e4f621c1198ad604c`. Roadmap totals: 131 tasks, 66 checked, 65 remaining; Phase 6 is 5/8; 5 of 15 phases are closed. No task, title, order, phase, or acceptance criterion was added or changed.
- `p6-network` is formally closed. The next task must be selected and scoped from the next unchecked item in the canonical Roadmap; no later task is authorized in advance. Freebuff remains validation-only; ChatGPT owns independent review, Git operations, and Roadmap/State synchronization.


## 74. Phase 6 p6-sandbox — Implemented, Validated, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-26)

- Official Roadmap task: `p6-sandbox` — «طراحی Sandbox واقعی برای کد و افزونه غیرقابل اعتماد». PR #47: https://github.com/bagheri135/Agent/pull/47; branch `feature/p6-sandbox`; base: `a68a98f7d7a2d2308e55671fb38c96826c10e98f`; validated PR head: `85f793d91b022fc1599f815f61087e8d79144465`; squash merge commit: `930d021`.
- Implemented `src/agent/sandbox.py` as a fail-closed OS-level sandbox runner with a Linux Bubblewrap backend: `SandboxPolicy`, `SandboxRequest`, `SandboxResult`, `SandboxRunner`, `SandboxBackend` abstraction, `BubblewrapBackend` and `UnsupportedSandboxBackend`.
- Security corrections from the focused security review were applied: runtime-root canonicalization, component ownership/permission validation (sticky ancestors allowed), device/inode identity pinning of the root and its `proc`/`dev`/`tmp`/`work` mount points, `O_DIRECTORY|O_NOFOLLOW` open with descriptor-bound `--ro-bind /proc/self/fd/<fd> /`, rejection of symlinked limit helpers, one combined `max_output_bytes` budget shared by stdout and stderr, real `setsid` process-tree termination tests, and explicit backend trust-boundary documentation.
- Exact-head validation on `85f793d91b022fc1599f815f61087e8d79144465`: Windows `uv sync --locked`, Ruff lint, Ruff format check, sandbox tests (203 passed, 46 skipped), full suite (876 passed, 70 skipped), `uv build`, `git diff --check` all succeeded. Linux Docker `python:3.12-slim` with bubblewrap 0.12.0, non-root uid 1000, `--privileged`: sandbox tests 247 passed / 2 skipped (chown requires privileges; non-Linux backend test), full suite 940 passed / 6 skipped; real Bubblewrap tests ran and did not skip. GitHub Actions CI run `51962888048` succeeded on the exact head.
- Changed files: `src/agent/sandbox.py`, `tests/test_sandbox.py`, `docs/architecture/sandbox-security.md`. No dependency, CI workflow, Runtime/Worker/Tool/Plugin integration, or out-of-scope change was made.
- PR #47 was squash-merged. Only the existing `p6-sandbox` checkbox was checked in `docs/roadmap/Agent_Roadmap.html`. Roadmap totals: 131 tasks, 67 checked, 64 remaining; Phase 6 is 6/8; 5 of 15 phases are closed. No task, title, order, phase, or acceptance criterion was added or changed.
- `p6-sandbox` is formally closed. The next task is selected from the next unchecked item in the canonical Roadmap (`p6-approval`).


## 75. Phase 6 p6-approval — Implemented, Validated, Squash-Merged, Roadmap-Synchronized, and Closed (2026-12-26)

- Official Roadmap task: `p6-approval` — «تأیید انسانی برای عملیات حساس و پرخطر». PR #48: https://github.com/bagheri135/Agent/pull/48; branch `feature/p6-approval`; base: `e6873cd`; validated PR head: `537618b99e9470218f003069b0a8d64120345377`; squash merge commit: `d474021`.
- Implemented `src/agent/approvals.py` as an in-memory, fail-closed, single-use human approval gate: `ApprovalRequest`, `ApprovalDecision`, `ApprovalPolicy`, `ApprovalRecord`, `ApprovalOutcome`, `ApprovalGate` and `compute_action_digest`.
- Behaviour: approvals bind the exact Agent, Tool ID, Tool version, operation class, full permission requirement set and SHA-256 digest of the canonical JSON action input; the approver must be a distinct human principal; decisions are final; a decision at or after expiry marks the request expired; authorization consumes the approval atomically under a lock; `prohibited` operations are always denied; missing, pending, denied, revoked, expired, consumed or malformed state denies with a stable reason.
- Exact-head validation on `537618b99e9470218f003069b0a8d64120345377`: Windows Ruff lint, Ruff format check, full suite (929 passed, 70 skipped), `uv build`, `git diff --check` all succeeded. Linux Docker `python:3.12-slim` with bubblewrap 0.12.0, non-root uid 1000: full suite 993 passed / 6 skipped. GitHub Actions CI run `51966815928` succeeded on the exact head.
- Changed files: `src/agent/approvals.py`, `tests/test_approvals.py`, `docs/architecture/human-approval.md`. No dependency, configuration, API, database, persistence, UI, audit, or out-of-scope change was made.
- PR #48 was squash-merged. Only the existing `p6-approval` checkbox was checked in `docs/roadmap/Agent_Roadmap.html`. Roadmap totals: 131 tasks, 68 checked, 63 remaining; Phase 6 is 7/8; 5 of 15 phases are closed. No task, title, order, phase, or acceptance criterion was added or changed.
- `p6-approval` is formally closed. The next task is selected from the next unchecked item in the canonical Roadmap (`p6-audit`).
