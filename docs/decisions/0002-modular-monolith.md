# ADR 0002: Modular Monolith as Initial Architecture

- Status: Accepted
- Date: 2026-12-20

## Context

Agent needs several cooperating components: registry, scheduler, task queue, workers,
orchestrator, tools, plugins, storage, and management API. The project is local-first and
single-user by default. The initial team is small and the design is still new.

## Decision

Agent starts as a modular monolith: one Python application with explicit internal module
boundaries under `src/agent/`. Components communicate through in-process interfaces, not over
a network. A component becomes a separate service only after a measured need appears.

## Alternatives considered

- Microservices from the start.
- A single unstructured codebase without module boundaries.
- A third-party workflow or actor framework as the base.

## Rationale

One process, one deployment, one log stream, and one test suite match local-first use. There
is no need for service discovery, message brokers, or distributed tracing. Module boundaries
keep the option to extract components later.

## Consequences

- Adding a component means adding a package with explicit interfaces and an ADR when the
  design is significant.
- Internal interface discipline replaces network contracts. Interfaces must stay explicit and
  documented.

## Risks

- Module boundaries can erode without review. Mitigation: architecture review for new
  modules and ADRs for significant boundaries.
- A single process shares a failure domain. Mitigation: later phases may run workers in
  separate processes where the roadmap requires them.

## Future implications

Extraction of a component into a separate service stays possible if boundary contracts are
clean. Distributed infrastructure (message brokers, containers, orchestration) is not part of
current scope.
