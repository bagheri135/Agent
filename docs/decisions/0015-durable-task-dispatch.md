# ADR 0015: Durable Task Admission and Queue Ordering

- **Status:** Accepted for Phase 4 \`p4-dispatch\`
- **Date:** 2026-12-22
- **Decision owners:** Agent project technical ownership

## Context

The Scheduler design requires a narrow Dispatch boundary that durably accepts due work. Task and queue state must survive process restart, and queue ordering must follow the existing Task domain contract. The platform is local-first and supports SQLite by default with PostgreSQL compatibility.

## Decision

1. Persist each logical Task in a \`tasks\` table; do not create an in-memory-only queue or add a broker dependency.
2. Allocate \`queue_seq\` from a singleton \`queue_counters\` row using an atomic database increment with \`RETURNING\`. Task insertion, sequence allocation, and transition to \`queued\` share one caller-owned transaction.
3. Enforce queue-sequence uniqueness among queued Tasks with a partial unique index. Order queued Tasks by priority descending and sequence ascending.
4. Require the owning Agent to exist and be enabled at admission. Snapshot priority, maximum attempts, and timeout from explicit values, Agent defaults, and platform defaults.
5. Require an injected Task type/version validator. Dispatch does not invent a catalog or accept unknown task types.
6. Store structured JSON input only, enforce the Task contract's 256 KiB UTF-8 input limit, and never interpret input as executable code or commands.
7. Keep Schedule FK validation and occurrence-level idempotency, queue claiming, retries, Execution history, Worker leases, and recovery in their dedicated roadmap tasks.

## Consequences

- A successful enqueue is durable across process restart.
- Transaction rollback removes both the Task and its allocated queue sequence.
- Queue admission is deterministic and testable on SQLite and PostgreSQL.
- The queue can be inspected without claiming work; this ADR does not define Worker acquisition or exactly-once execution.

## Alternatives considered

- **In-memory queue:** rejected because queued work would be lost on process shutdown or crash.
- **Redis/Celery or another broker:** rejected because the current local-first modular monolith does not justify a mandatory external service.
- **Compute \`MAX(queue_seq) + 1\`:** rejected because concurrent writers can allocate the same value.
- **Let Dispatch execute Agent code:** rejected because queue admission and Worker execution are separate domain responsibilities.
