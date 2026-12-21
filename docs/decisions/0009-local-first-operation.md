# ADR 0009: Local-First Operation

- Status: Accepted
- Date: 2026-12-20

## Context

Agent is designed for users who want automation on their own machine without mandatory cloud
services or paid AI APIs. Users must keep control of data and secrets.

## Decision

Agent runs on a single local machine by default. Core features must work without cloud
services. Deterministic jobs must not call a model. Local model providers such as Ollama are
optional. Data, configuration, and secrets stay local unless an approved integration sends
something outside. The default API bind address stays on the loopback interface.

## Alternatives considered

- Cloud-hosted SaaS as the primary form.
- Cloud dependency for scheduling or storage.
- Mandatory paid model API.

## Rationale

Local-first matches user control, privacy, offline use, and low cost. It also keeps the
architecture simple: no multi-tenant hosting, billing, or remote auth in the base.

## Consequences

- Features must declare any external network use as an explicit permission.
- The local machine is the first trust boundary; later permission enforcement adds finer
  boundaries inside it.
- Backup and recovery must be possible without a cloud account.

## Risks

- Local-only limits multi-machine access. A remote access feature would need explicit design
  and permission controls.
- Local data loss. Mitigation: the recovery requirements in
  `docs/architecture/data-retention-and-recovery.md`.

## Future implications

Optional integrations and model providers are allowed only if the core still works without
them. Any cloud feature needs explicit roadmap approval and an ADR.
