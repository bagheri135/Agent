# Secret Management and Redaction

**Status:** Implemented for Phase 6 task `p6-secrets`, pending exact-SHA validation and review.
**Scope:** Secret references, an injectable synchronous `SecretStore` contract with approved OS
credential-store backends and fail-closed behavior, an explicit test-only in-memory store, a
central redaction function, logging coverage, and strict redaction at the existing persistence
boundaries. Tool/Plugin execution wiring, approval, audit, backup encryption, and secret export
are out of scope.

## Secret references

`SecretRef` in `src/agent/secrets.py` is a frozen logical reference with a single `name` field.
The name is 1 to 200 characters of letters, digits, `.`, `_`, `:`, or `-`, with no whitespace,
control characters, or path separators. A reference never carries a value, a file path, or a
backend name, and it serializes to JSON as `{"name": "..."}` (`to_dict`/`from_dict`,
`to_json`/`from_json`). `str` and `repr` show only the name. Holding a `SecretRef` is not
authorization to read the secret; permission enforcement belongs to its own roadmap tasks.

## SecretStore contract

`SecretStore` is a synchronous, runtime-checkable protocol:

- `set(ref, value)` stores a new value or replaces the previous one.
- `get(ref)` returns the value or raises `SecretNotFoundError`.
- `delete(ref)` is idempotent when the secret is absent.
- `exists(ref)` returns `False` when the secret is absent.

Empty values and invalid references raise `SecretValidationError`. Domain errors are
`SecretError`, `SecretNotFoundError`, `SecretStoreUnavailableError`, `SecretAccessDeniedError`,
`SecretStoreError`, and `SensitiveDataError`. Raw backend exceptions are translated into these
domain errors with `raise ... from None`, so backend details and secret values never reach the
caller or a traceback.

## OS credential-store backends

The only accepted backends are the OS credential stores provided by `keyring`:

| Platform | Approved backend |
| --- | --- |
| Windows | Windows Credential Locker (`keyring.backends.Windows.WinVaultKeyring`) |
| macOS | macOS Keychain (`keyring.backends.macOS.Keyring`) |
| Linux | Freedesktop Secret Service (`keyring.backends.SecretService.Keyring`) |

- A backend is used only when its class is on the approved list for the current platform.
- Plaintext, file-based, null, fail, and chained backends are rejected.
- Auto-detection is allowed, but the detected backend must pass the approved-list check.
- An unavailable, locked, or unreachable store raises `SecretStoreUnavailableError`.
- There is no fallback to a file, database, environment variable, or configuration value.
- `AGENT_SECRET_BACKEND` (`auto`, `windows`, `macos`, `linux`; default `auto`) selects the
  backend. A selection that does not match the current platform fails closed on the secret
  operation.
- The store is created lazily on first use, so an unavailable credential store never blocks
  application startup or parts of the application that do not need secrets.

`InMemorySecretStore` exists only for tests and explicit injection. It is never selected
automatically, never used as a fallback, and tests use fake values only.

## Redaction

`redact(value, *, known_secrets=(), strict=False)` is the central redaction function.

- Normal mode replaces sensitive content with `[REDACTED]` and preserves the JSON structure.
- `strict=True` raises `SensitiveDataError` instead of silently changing the value.
- Strings are scanned for known secret values (explicitly supplied and registered by
  `SecretStore` set/get calls) and for these credential patterns: `Bearer`/`Basic`
  authorization values, `password`/`passwd`/`pwd`/`passphrase`, `token` and token variants,
  `api_key`/`apikey`, `secret`/`client_secret`/`secret_key`, `aws_secret_access_key`,
  `credential`/`credentials`, `access_key`/`access_key_id`, `private_key`, `authorization`/`auth`
  key/value pairs, AWS access key IDs, GitHub tokens (`ghp_`, `gho_`, `ghu_`, `ghs_`, `ghr_`,
  `github_pat_`), OpenAI-style `sk-` keys, and PEM private key blocks.
- Mapping values under secret-like key names are replaced; metadata keys such as `token_count`
  or `secret_name` are left unchanged.
- Non-JSON objects are never converted to strings by `redact`; they pass through unchanged.

### Logging coverage

`SecretRedactionFilter` is installed on the Recovery logger (`src/agent/recovery.py`) through
`install_logging_redaction`. It redacts the formatted message, `LogRecord.args`, structured
extra fields, `exc_info`, and `stack_info`. If redaction itself fails, the filter fails closed:
the record is emitted with `[REDACTED]` instead of raw content.

### Persistence boundaries

The existing free-form JSON document boundaries call `redact(..., strict=True)` before
persisting, so sensitive content is rejected rather than silently rewritten:

| Model | Field | Behavior |
| --- | --- | --- |
| Task | `input_document` | `redact(..., strict=True)` in Dispatch `enqueue` |
| Task | `output_document` | `redact(..., strict=True)` in Runtime before success is recorded |
| Schedule | `input_document` | `redact(..., strict=True)` in `ScheduleService.create_schedule` |
| Execution | `result_document` | same Runtime output path as `Task.output_document` |
| Execution | `error_document` | `redact(..., strict=True)` before it is stored |
| AgentConfig | `config_document` | existing `configuration.py` validation, including `secrets.raw_credentials_forbidden` |

A Task whose Handler returns sensitive output fails with `error_kind = "output_invalid"` and
persists no output. A Task input or Schedule input containing sensitive content is rejected with
`SensitiveDataError`. Agent configuration validation shares `SECRET_KEY_PARTS` with this module
and is unchanged in strength.

Event and Message have no table or persistence path yet. No table or migration is added here;
the redaction function is ready for their payloads, and the prohibition on placing secrets in
Event and Message payloads is recorded in this document.

## Guarantees and boundaries

- Secret values are never written to logs, error messages, tracebacks, task results, events, or
  messages by the covered paths.
- Redaction is a safety net, not a substitute for keeping secrets out of documents.
- This module does not deliver secrets to Handlers, Tools, or Plugins, does not implement
  approval or audit storage, does not encrypt backups or export secrets, and does not add a
  Secret table or migration.
- Tests run without a real credential store on all three platforms; the native backend test
  skips when the OS store is unavailable.
