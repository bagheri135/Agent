# ADR 0021: Secret Management and Redaction

- **Status:** Proposed for implementation task `p6-secrets`
- **Date:** 2026-12-26
- **Decision owners:** Agent project maintainers

## Context

The security model requires secure secret management, fail-safe behavior, and a prohibition on
embedding secrets in logs or source. The data-retention contract requires that secrets, tokens,
passwords, and raw credentials never enter logs, error traces, results, events, or messages, that
agents and plugins receive secret references with resolution at the point of use, and that a
redaction layer filters known secret values and common credential patterns before log writes.
Before this task the codebase had no secret reference, no secret store contract, no redaction
layer, and no logging configuration; only the Recovery logger emitted tracebacks, and the
existing persistence boundaries stored free-form JSON documents as-is.

## Decision

1. Define `SecretRef` as a frozen logical reference that never carries a value, a path, or a
   backend name, and serializes to JSON as `{"name": "..."}`.
2. Define a synchronous, injectable `SecretStore` protocol with `set`, `get`, `delete`, and
   `exists`, and a closed set of domain errors. Raw backend exceptions are translated with
   `raise ... from None` so backend details never reach callers or tracebacks.
3. Accept only approved OS credential-store backends through `keyring`: Windows Credential
   Locker, macOS Keychain, and Freedesktop Secret Service. Reject plaintext, file-based, null,
   fail, and chained backends. Fail closed with `SecretStoreUnavailableError` when the store is
   unavailable or locked; never fall back to a file, database, environment variable, or
   configuration value.
4. Select the backend with `AGENT_SECRET_BACKEND` (`auto`, `windows`, `macos`, `linux`; default
   `auto`). A selection that does not match the platform fails closed on the secret operation.
   The store is created lazily so an unavailable store never blocks startup.
5. Provide `InMemorySecretStore` only for tests and explicit injection; it is never selected
   automatically.
6. Provide one central `redact(value, *, known_secrets=(), strict=False)` function covering
   known secret values and the mandatory credential patterns. Normal mode replaces sensitive
   content with `[REDACTED]`; strict mode raises `SensitiveDataError` instead of silently
   changing data.
7. Install a `SecretRedactionFilter` on the Recovery logger covering message, args, structured
   fields, exception text, and traceback, failing closed when redaction itself fails.
8. Call `redact(..., strict=True)` at the existing persistence boundaries: Task
   `input_document` and `output_document`, Schedule `input_document`, and Execution
   `result_document` and `error_document`. Agent configuration validation keeps its existing
   `secrets.raw_credentials_forbidden` rule and shares `SECRET_KEY_PARTS`.
9. Add no Secret table, migration, Event or Message storage, Tool/Plugin wiring, approval, audit,
   backup encryption, or secret export in this task.

## Guarantees and boundaries

- Secret values are never stored in plaintext by the covered paths and never appear in logs,
  error messages, tracebacks, task results, events, or messages.
- Redaction is a safety net; documents must still keep secrets out by design.
- Tests use fake values only and run without a real credential store on all three platforms; the
  native backend test skips when the OS store is unavailable.
- Delivery of secrets to Handlers, Tools, and Plugins, approval workflow, audit logging, backup
  encryption, secret export/import, and a secret management UI remain out of scope for later
  roadmap tasks.
