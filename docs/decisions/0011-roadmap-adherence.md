# ADR 0011: Strict Adherence to the Approved Roadmap

- Status: Accepted
- Date: 2026-12-20

## Context

Agent is developed in phases against a roadmap approved by the user in an HTML document. Scope
creep, reordered phases, or invented capabilities would make progress hard to verify and could
break the project's constraints.

## Decision

The approved HTML roadmap is the single immutable source of scope:

- Do not add, remove, rename, or reorder phases.
- Do not add capabilities or development stages.
- Do not modify the scope, structure, or wording of the HTML roadmap. Only explicitly
  approved checkbox states may be synchronized in the repository copy
  (`docs/roadmap/Agent_Roadmap.html`).
- Architectural recommendations do not become phases or capabilities.
- New ideas outside the roadmap are recorded only as deferred ideas.
- Implement one approved phase at a time. The next phase starts only with explicit approval.

## Alternatives considered

- Let architecture work expand scope.
- Treat suggestions as implicit approval.

## Rationale

Clear scope lets the user control the project and lets each phase be verified. It also avoids
committing to features before their phase is designed.

## Consequences

- Acceptance criteria may clarify verification only, never expand scope.
- Documents must report when a needed reference (such as the HTML roadmap) is unavailable
  instead of guessing.

## Risks

- A strict gate may slow useful ideas. Mitigation: deferred ideas list.
- Acceptance criteria may lag until the roadmap reference is available. Mitigation: report
  the gap clearly.

## Future implications

Every future milestone report must state which approved roadmap items it covers and must not
claim completion without user approval.
