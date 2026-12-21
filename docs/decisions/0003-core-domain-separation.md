# ADR 0003: Explicit Separation of Agent, Task, Schedule, Execution, and Worker

- Status: Accepted
- Date: 2026-12-20

## Context

Agent models definitions, timing rules, work items, attempts, runtime processes, and
extensions. If these concepts are merged, history becomes ambiguous and recovery becomes
unsafe. For example, a worker crash must not erase the task, and a schedule edit must not
rewrite past results.

## Decision

Keep six distinct concepts with separate identities and ownership:

- **Agent**: persistent identity, configuration, and permissions.
- **Task**: logical unit of work owned by one agent.
- **Schedule**: timing rule that creates tasks; one task per due occurrence.
- **Execution**: one attempt of one task, append-only outcome.
- **Worker**: runtime process that leases and runs executions; identity separate from agent
  identity.
- **Plugin**: extension package contributing capabilities; does not own tasks or executions.

Conceptual boundaries are defined in `docs/architecture/domain-model.md`. Concrete data
models are deferred to the persistence phase.

## Alternatives considered

- Merge Task and Execution into one record.
- Store schedules as fields on tasks.
- Treat the agent and its worker as one identity.

## Rationale

Separating attempts from tasks makes retries, cancellation, and history clear. Separating
schedules makes duplicate prevention and missed-run policy possible. Separating worker
identity makes permissions independent of runtime placement.

## Consequences

- Records reference each other by stable identifiers.
- Every retry is a new Execution.
- Worker recovery uses leases and heartbeats, not task ownership.

## Risks

- More records and joins than a combined model. Mitigation: keep the concepts minimal and
  avoid unnecessary tables for pure definitions.
- Boundary drift if later features bypass the concepts. Mitigation: review against the domain
  model.

## Future implications

The domain model becomes the reference for schema design, API design, and tests in later
phases. Changing these boundaries requires a new ADR.
