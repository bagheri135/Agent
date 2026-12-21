# ADR 0013: Event Records and Messages as Separate Concepts

- Status: Proposed (review pending; transport and storage deferred)
- Date: 2026-12-21

## Context

Agent components need to report facts and communicate without bypassing entity ownership,
permissions, or persistence rules. ADR 0003 separates six core concepts. It does not define
how components exchange facts and requests. Calling both facts and delivery requests an
"event" would blur accepted state, replay, duplicate delivery, and authorization.

## Decision

Define two distinct communication concepts in `docs/architecture/domain-model.md`:

- **Event**: an immutable, past-tense fact record with stable identity, type, schema version,
  producer, subject references, occurrence time, structured payload, and safe metadata.
  Accepted Events are append-only and validated in full. They never change state.
- **Message**: a delivery envelope with one kind (`event_notification`, `command`, `query`,
  or `reply`), sender, logical recipients, and either an Event reference or a validated
  structured payload. A Message is not an authoritative fact record.

The contract requires idempotent consumers per `event_id` or `message_id`, permits duplicate
delivery, guarantees no global ordering, and does not promise exactly-once delivery. Domain
Event recording is atomic with its persisted state transition when persistence exists. The
contract selects no broker, transport, queue, database schema, delivery guarantee level, or
event type catalog. Validation of `causation_id` references and retention of referenced
Messages depend on the future transport and storage design; a referenced Message is not
required to be stored or retrievable by this contract. Message has no `metadata` field;
the Event metadata rules and limits apply only to Event metadata.

## Alternatives considered

- Treat messages and events as one record type.
- Publish Events directly from plugins, workers, or future services into core state.
- Promise exactly-once delivery or global ordering in the domain contract.
- Select a broker or queue technology during this mission.

## Rationale

Separating facts from delivery keeps entity state authoritative and lets delivery retries,
duplicates, and future transport choices change without weakening fencing, Task occurrence
uniqueness, or Execution outcomes. Keeping transport and schema undecided avoids locking the
project before Phase 3 and Phase 4 decisions.

## Consequences

- Domain Events and Messages have separate identities and validation rules.
- Every subscriber and Message handler must be idempotent.
- Audit, logs, and monitoring remain separate contracts and cannot be replaced by Events.
- Plugin subscriptions and Message handlers go through the extension contract and Agent
  permissions.

## Risks

- Duplicate processing if a consumer is not idempotent. Mitigation: contract requirement and
  a persisted duplicate-suppression or idempotent operation in later phases.
- Sensitive data in payloads or metadata. Mitigation: explicit prohibition, size bounds,
  validation, and the later redaction layer.
- Scope pressure to choose a transport early. Mitigation: broker, queue, delivery guarantees,
  and schema registry remain deferred listed selections.

## Future implications

Phase 3 supplies persistence and atomic recording. Phase 4 supplies dispatch and a durable
queue. Phase 6 supplies audit enforcement and redaction. Phase 8 supplies logging,
correlation propagation, and alert notification Events. Phase 10 supplies multi-agent
coordination audit. Changing the Event/Message boundary requires a new ADR.
