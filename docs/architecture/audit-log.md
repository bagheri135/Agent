# Audit Log and Security Boundary Tests

**Status:** Implemented for Phase 6 task `p6-audit`.
**Scope:** An append-only, hash-chained, redacted in-memory audit log for security-relevant
events, plus cross-boundary security tests that verify every security boundary fails closed and
records denials without leaking secrets. It is not durable storage, a log shipper, an API, or an
enforcement point.

## Concepts

- **Audit event:** an immutable record with a monotonic `sequence`, a deterministic `event_id`
  (`evt-00000001`, 8-digit zero-padded sequence), an `event_type`, a timezone-aware `occurred_at`, the acting principal
  (`actor_id`), the optional `agent_id`, the `action`, an optional `resource`, an `outcome`
  (`allowed`, `denied`, `failed`), a stable `reason`, redacted `details`, the `previous_hash`
  and the `entry_hash`.
- **Event types:** `permission.grant`, `permission.denial`, `approval.request`,
  `approval.decision`, `approval.revocation`, `approval.outcome`, `tool.invocation`,
  `secret.access`, `filesystem.access`, `network.access`, `sandbox.execution` and
  `security.violation`.
- **Hash chain:** every event's `entry_hash` is the SHA-256 digest of a canonical JSON
  representation of all of its fields including `previous_hash`. The first event links to the
  genesis hash (`0` × 64). Changing, removing, reordering or inserting an event breaks the chain.
- **Verification:** `AuditLog.verify()` and `verify_events()` recompute the chain and report the
  first invalid sequence with a stable reason (`sequence_mismatch`, `previous_hash_mismatch`,
  `entry_hash_mismatch`, `invalid_event`).

## Redaction

Every recorded text field (`actor_id`, `agent_id`, `action`, `reason`, `resource`) and every
detail key and value passes through the Secret Management redaction rules before storage:
registered secret values, credential key/value patterns, authorization headers, PEM blocks and
provider token formats are replaced with `[REDACTED]`. Detail values are limited to strings,
finite numbers, booleans or null; nested structures are rejected rather than serialized. An event
whose hash is computed over redacted content still verifies, and exported JSON Lines are checked
for unredacted content when loaded.

## Capacity and export

`AuditLog(max_events=...)` is a hard limit: when the log is full, `append` raises
`AuditLogFullError` instead of dropping or overwriting records. `to_jsonl()` exports the chain as
JSON Lines; `load_jsonl()` parses an export back into events, validates every field, rejects
unredacted content and refuses a broken chain.

## Security boundary tests

`tests/test_security_boundaries.py` exercises the boundaries together:

- **Permission boundary:** a requirement with no grant denies as `grant_missing`; malformed input
  denies as `invalid_request`.
- **Approval boundary:** an operation without an approval denies as `approval_missing`;
  `prohibited` operations are always denied; self-approval is rejected and recorded as a
  `security.violation`.
- **Filesystem boundary:** an unauthorized read raises `FilesystemAuthorizationError`; a path
  traversal raises `FilesystemPathError` even with a valid grant.
- **Network boundary:** a destination outside the allowlist raises `NetworkDestinationError` and
  a missing grant raises `NetworkAuthorizationError`; the resolver is never called on denial.
- **Sandbox boundary:** an untrusted runtime root is rejected at policy construction; a backend
  whose verification fails raises `SandboxIsolationError` and no process is started.
- **Secret and audit boundaries:** secrets are redacted in values, log records and audit events;
  strict redaction raises `SensitiveDataError`; tampered exports are rejected.
- **Tool Registry boundary:** lookup returns metadata only, never a handler or an invocation
  method; prohibited operations cannot be registered.

## Security boundaries and deferred work

- The audit log is in-memory only. Durable storage that survives restarts and backup restoration,
  retention policy, tamper-evident external anchoring and log shipping belong to later roadmap
  tasks.
- The audit log does not enforce anything: it records what the permission, approval, filesystem,
  network, secret and sandbox boundaries decided. A future invocation gateway must call those
  boundaries and record their outcomes.
- No dependency, configuration, API, database, or plugin-loading change is introduced.
