# ADR 0012: PROJECT_STATE.md as the Authoritative Project State Record

- Status: Accepted
- Date: 2026-12-20

## Context

The repository has several documents: README, architecture overview, ADRs, acceptance
criteria, and PR descriptions. Without one authoritative record, status descriptions drift and
readers cannot tell what is implemented from what is planned.

## Decision

`PROJECT_STATE.md` at the repository root is the single authoritative record of the actual
project state. It records verified facts, commit SHAs, PR status, test and CI results,
architecture decisions, risks, deferred ideas, and the next approved step. Every future
implementation milestone must update it before acceptance. Other documents must not contradict
it; they may link to it.

## Alternatives considered

- Use GitHub issues or a project board as the state record.
- Keep status only in README.
- Rely on PR descriptions.

## Rationale

A versioned file travels with the code, is reviewed in pull requests, and survives repository
hosting changes. It keeps local and remote state together.

## Consequences

- Milestone completion requires a `PROJECT_STATE.md` update in the same change.
- Facts in the file must be verified and dated; unverified items are marked as such.
- A file cannot contain its own commit SHA, so the document records the SHA of the reviewed
  code and the current commit is recorded at the next update or in the PR.

## Risks

- Stale content if updates are skipped. Mitigation: no milestone accepted without the update.
- Duplicated status in README. Mitigation: README stays short and points to
  `PROJECT_STATE.md`.

## Future implications

The format of `PROJECT_STATE.md` stays stable so future milestones can update it quickly. Any
structural change needs a new ADR or an amendment to this one.
