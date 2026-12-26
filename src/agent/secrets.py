"""Secure secret references, OS credential store access, and redaction.

This module implements the Phase 6 ``p6-secrets`` contract:

- ``SecretRef`` is a logical reference that never carries a secret value.
- ``SecretStore`` is a synchronous, injectable protocol with approved OS
  credential-store backends and fail-closed behavior. No plaintext, file,
  database, environment, or configuration fallback exists.
- ``InMemorySecretStore`` exists only for explicit test injection.
- ``redact`` is the central redaction function for known secret values and
  common credential patterns. ``SecretRedactionFilter`` applies it to every
  log record, and persistence boundaries call it in strict mode.
"""

from __future__ import annotations

import errno
import importlib
import json
import logging
import re
import sys
import traceback
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

REDACTED = "[REDACTED]"

_SERVICE_NAME = "agent.secrets"
_PROBE_SECRET_NAME = "__agent_availability_probe__"

# Shared with agent.configuration so configuration validation and redaction
# agree on what a secret-like key name is.
SECRET_KEY_PARTS = frozenset(
    {
        "password",
        "passwd",
        "token",
        "secret",
        "apikey",
        "privatekey",
        "credential",
        "authorization",
        "accesskey",
    }
)

# Key names that mention a secret word but describe metadata, not a value.
_NON_SECRET_KEY_SUFFIXES = frozenset(
    {
        "count",
        "type",
        "name",
        "length",
        "size",
        "ttl",
        "expiry",
        "expires",
        "at",
        "url",
        "uri",
        "endpoint",
        "header",
        "prefix",
        "format",
        "algorithm",
        "enabled",
        "required",
        "mode",
        "kind",
        "source",
        "path",
        "file",
        "env",
        "var",
        "ref",
        "reference",
        "id",
        "ids",
        "version",
        "limit",
        "max",
        "min",
        "timeout",
        "seconds",
        "ms",
        "status",
        "state",
        "policy",
        "provider",
        "backend",
    }
)

_SECRET_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,199}$")

_APPROVED_BACKENDS: dict[str, tuple[str, str]] = {
    "windows": ("keyring.backends.Windows", "WinVaultKeyring"),
    "macos": ("keyring.backends.macOS", "Keyring"),
    "linux": ("keyring.backends.SecretService", "Keyring"),
}
_BACKEND_SELECTIONS = frozenset({"auto", *_APPROVED_BACKENDS})

# --- Redaction patterns -----------------------------------------------------

_PEM_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)
_PEM_PRIVATE_KEY_UNTERMINATED = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*")
_AUTHORIZATION_HEADER = re.compile(
    r"(?i)\b((?:proxy-)?authorization\s*[:=]\s*[\"']?)(bearer|basic|token|digest)\s+"
    r"([^\s,;\"'()\[\]{}<>]+)"
)
_AUTH_SCHEME_TOKEN = re.compile(r"(?i)\b(Bearer|Basic)\s+([^\s,;\"'()\[\]{}<>]+)")
# Common English words that follow "bearer" or "basic" in ordinary prose rather
# than an authorization credential. Any other non-empty token is redacted.
_AUTH_PROSE_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "being",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "him",
        "his",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "may",
        "me",
        "might",
        "must",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "shall",
        "she",
        "should",
        "so",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "whom",
        "whose",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "auth",
        "authentication",
        "authorization",
        "credential",
        "credentials",
        "header",
        "headers",
        "idea",
        "ideas",
        "information",
        "knowledge",
        "need",
        "needs",
        "scheme",
        "schemes",
        "skills",
        "token",
        "tokens",
        "value",
        "values",
    }
)
_GITHUB_TOKEN = re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")
_GITHUB_PAT = re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")
_OPENAI_STYLE_KEY = re.compile(r"\bsk-(?:proj-|live-|test-|ant-)?[A-Za-z0-9_-]{16,}\b")
_AWS_ACCESS_KEY_ID = re.compile(r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA|AIPA|ANPA|ANVA)[A-Z0-9]{16}\b")
_KEY_VALUE_CREDENTIAL = re.compile(
    r"(?i)([\"']?)\b("
    r"password|passwd|pwd|passphrase|"
    r"token|access[_-]?token|refresh[_-]?token|auth[_-]?token|"
    r"api[_-]?key|apikey|"
    r"secret|client[_-]?secret|secret[_-]?key|aws[_-]?secret[_-]?access[_-]?key|"
    r"credentials?|access[_-]?key(?:[_-]?id)?|private[_-]?key|"
    r"authorization|auth"
    r")\b\1(\s*[:=]\s*)(?:\"([^\"]*)\"|'([^']*)'|([^\s\"',;}]+))"
)
_AUTH_SCHEMES = frozenset({"bearer", "basic", "token", "digest"})

# --- Known secret registry --------------------------------------------------

_KNOWN_SECRETS: dict[str, None] = {}


def register_known_secret(value: str) -> None:
    """Remember one secret value in memory so redaction can match it exactly."""
    if isinstance(value, str) and value:
        _KNOWN_SECRETS[value] = None


def known_secret_values() -> tuple[str, ...]:
    """Return the registered known secret values, oldest first."""
    return tuple(_KNOWN_SECRETS)


def clear_known_secrets() -> None:
    """Forget every registered known secret value (used by tests)."""
    _KNOWN_SECRETS.clear()


# --- Errors -----------------------------------------------------------------


class SecretError(Exception):
    """Base class for secret-domain errors."""


class SecretValidationError(SecretError, ValueError):
    """Raised for an invalid secret reference or secret value."""


class SecretNotFoundError(SecretError):
    """Raised when a referenced secret has no stored value."""


class SecretStoreUnavailableError(SecretError):
    """Raised when no approved, reachable OS credential store exists."""


class SecretAccessDeniedError(SecretError):
    """Raised when the OS credential store denies access."""


class SecretStoreError(SecretError):
    """Raised when an OS credential store operation fails."""


class SensitiveDataError(SecretError):
    """Raised when sensitive data is found where it must never be stored or logged."""


# --- Secret reference -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SecretRef:
    """Logical reference to one secret. It never carries a secret value."""

    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _SECRET_NAME_PATTERN.match(self.name):
            raise SecretValidationError(
                "secret name must be 1 to 200 characters of letters, digits, '.', '_', ':', or '-'"
            )

    def to_dict(self) -> dict[str, str]:
        """Return a JSON-serializable representation of this reference."""
        return {"name": self.name}

    def to_json(self) -> str:
        """Return this reference as a JSON object string."""
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def from_dict(cls, data: object) -> SecretRef:
        """Build a reference from its JSON-serializable representation."""
        if not isinstance(data, Mapping) or set(data) != {"name"}:
            raise SecretValidationError("secret reference must be an object with only 'name'")
        return cls(data["name"])

    @classmethod
    def from_json(cls, text: str) -> SecretRef:
        """Build a reference from a JSON object string."""
        if not isinstance(text, str):
            raise SecretValidationError("secret reference JSON must be a string")
        try:
            data = json.loads(text)
        except ValueError as error:
            raise SecretValidationError("secret reference JSON is invalid") from error
        return cls.from_dict(data)

    def __str__(self) -> str:
        return f"SecretRef({self.name})"

    def __repr__(self) -> str:
        return f"SecretRef(name={self.name!r})"


def _require_ref(ref: object) -> SecretRef:
    if not isinstance(ref, SecretRef):
        raise SecretValidationError("secret reference must be a SecretRef")
    return ref


def _require_value(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise SecretValidationError("secret value must be a non-empty string")
    return value


# --- Secret store protocol --------------------------------------------------


@runtime_checkable
class SecretStore(Protocol):
    """Synchronous contract for storing and retrieving secret values."""

    def set(self, ref: SecretRef, value: str) -> None: ...

    def get(self, ref: SecretRef) -> str: ...

    def delete(self, ref: SecretRef) -> None: ...

    def exists(self, ref: SecretRef) -> bool: ...


class InMemorySecretStore:
    """Explicit test-only store. It is never selected automatically."""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    def set(self, ref: SecretRef, value: str) -> None:
        reference = _require_ref(ref)
        secret = _require_value(value)
        self._values[reference.name] = secret
        register_known_secret(secret)

    def get(self, ref: SecretRef) -> str:
        reference = _require_ref(ref)
        if reference.name not in self._values:
            raise SecretNotFoundError("secret was not found")
        value = self._values[reference.name]
        register_known_secret(value)
        return value

    def delete(self, ref: SecretRef) -> None:
        reference = _require_ref(ref)
        self._values.pop(reference.name, None)

    def exists(self, ref: SecretRef) -> bool:
        reference = _require_ref(ref)
        return reference.name in self._values


# --- OS credential store backend --------------------------------------------


def _platform_name() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    raise SecretStoreUnavailableError("no approved OS credential store exists for this platform")


def _approved_backend_class(platform: str) -> type[Any]:
    module_name, class_name = _APPROVED_BACKENDS[platform]
    try:
        module = importlib.import_module(module_name)
        backend_class = getattr(module, class_name)
    except Exception:
        raise SecretStoreUnavailableError("approved OS credential store is not available") from None
    return backend_class


def _is_approved_backend(backend: object, platform: str) -> bool:
    module_name, class_name = _APPROVED_BACKENDS[platform]
    backend_type = type(backend)
    return backend_type.__module__ == module_name and backend_type.__name__ == class_name


def _resolve_backend(selection: str) -> Any:
    if not isinstance(selection, str) or selection not in _BACKEND_SELECTIONS:
        raise SecretStoreUnavailableError("unsupported secret backend selection")
    platform = _platform_name()
    if selection != "auto" and selection != platform:
        raise SecretStoreUnavailableError(
            "configured secret backend is not supported on this platform"
        )
    try:
        import keyring
    except Exception:
        raise SecretStoreUnavailableError("OS credential store support is not available") from None
    try:
        detected = keyring.get_keyring()
    except Exception:
        detected = None
    if detected is not None and _is_approved_backend(detected, platform):
        _verify_backend_available(detected)
        return detected
    backend_class = _approved_backend_class(platform)
    try:
        candidate = backend_class()
    except Exception:
        raise SecretStoreUnavailableError("approved OS credential store is not available") from None
    if not _is_approved_backend(candidate, platform):
        raise SecretStoreUnavailableError("approved OS credential store is not available")
    _verify_backend_available(candidate)
    return candidate


def _secretstorage_errors() -> Any | None:
    try:
        import secretstorage.exceptions as secretstorage_errors
    except Exception:
        return None
    return secretstorage_errors


def _is_error_named(error: Exception, module_errors: Any | None, name: str) -> bool:
    if module_errors is None:
        return False
    error_class = getattr(module_errors, name, None)
    return isinstance(error_class, type) and isinstance(error, error_class)


def _is_read_missing_error(error: Exception) -> bool:
    """Return whether a read-side backend error means the item does not exist."""
    return _is_error_named(error, _secretstorage_errors(), "ItemNotFoundException")


def _is_delete_missing_error(error: Exception) -> bool:
    """Return whether a delete-side backend error means the item is already absent."""
    try:
        import keyring.errors as keyring_errors

        if isinstance(error, keyring_errors.PasswordDeleteError):
            return True
    except Exception:
        pass
    return _is_read_missing_error(error)


def _map_backend_error(error: Exception) -> SecretError:
    """Translate a raw backend exception into a safe domain error."""
    try:
        import keyring.errors as keyring_errors
    except Exception:
        keyring_errors = None
    if keyring_errors is not None:
        if isinstance(error, keyring_errors.KeyringLocked):
            return SecretStoreUnavailableError("OS credential store is locked")
        if isinstance(error, (keyring_errors.NoKeyringError, keyring_errors.InitError)):
            return SecretStoreUnavailableError("OS credential store is unavailable")
        if isinstance(error, PermissionError):
            return SecretAccessDeniedError("access to the OS credential store was denied")
        if isinstance(error, keyring_errors.KeyringError):
            return SecretStoreError("OS credential store operation failed")
    secretstorage_errors = _secretstorage_errors()
    if _is_error_named(error, secretstorage_errors, "SecretServiceNotAvailableException"):
        return SecretStoreUnavailableError("OS credential store is unavailable")
    if _is_error_named(error, secretstorage_errors, "LockedException"):
        return SecretStoreUnavailableError("OS credential store is locked")
    if _is_error_named(error, secretstorage_errors, "PromptDismissedException"):
        return SecretAccessDeniedError("access to the OS credential store was denied")
    if _is_error_named(error, secretstorage_errors, "ItemNotFoundException"):
        return SecretNotFoundError("secret was not found")
    if _is_error_named(error, secretstorage_errors, "SecretStorageException"):
        return SecretStoreError("OS credential store operation failed")
    if isinstance(error, PermissionError):
        return SecretAccessDeniedError("access to the OS credential store was denied")
    if isinstance(error, OSError) and error.errno in {errno.EACCES, errno.EPERM}:
        return SecretAccessDeniedError("access to the OS credential store was denied")
    return SecretStoreError("OS credential store operation failed")


def _verify_backend_available(backend: Any) -> None:
    """Probe the backend with a read-only lookup so unavailable stores fail closed."""
    try:
        backend.get_password(_SERVICE_NAME, _PROBE_SECRET_NAME)
    except Exception as error:
        if _is_read_missing_error(error):
            return
        raise _map_backend_error(error) from None


class OsSecretStore:
    """SecretStore backed by the approved OS credential store only."""

    def __init__(self, backend: Any, *, platform: str | None = None) -> None:
        resolved_platform = platform or _platform_name()
        if resolved_platform not in _APPROVED_BACKENDS or not _is_approved_backend(
            backend, resolved_platform
        ):
            raise SecretStoreUnavailableError(
                "secret backend is not an approved OS credential store"
            )
        self._backend = backend

    def set(self, ref: SecretRef, value: str) -> None:
        reference = _require_ref(ref)
        secret = _require_value(value)
        try:
            self._backend.set_password(_SERVICE_NAME, reference.name, secret)
        except Exception as error:
            raise _map_backend_error(error) from None
        register_known_secret(secret)

    def get(self, ref: SecretRef) -> str:
        reference = _require_ref(ref)
        try:
            value = self._backend.get_password(_SERVICE_NAME, reference.name)
        except Exception as error:
            if _is_read_missing_error(error):
                raise SecretNotFoundError("secret was not found") from None
            raise _map_backend_error(error) from None
        if value is None:
            raise SecretNotFoundError("secret was not found")
        register_known_secret(value)
        return value

    def delete(self, ref: SecretRef) -> None:
        reference = _require_ref(ref)
        try:
            self._backend.delete_password(_SERVICE_NAME, reference.name)
        except Exception as error:
            if _is_delete_missing_error(error):
                return
            raise _map_backend_error(error) from None

    def exists(self, ref: SecretRef) -> bool:
        reference = _require_ref(ref)
        try:
            return self._backend.get_password(_SERVICE_NAME, reference.name) is not None
        except Exception as error:
            if _is_read_missing_error(error):
                return False
            raise _map_backend_error(error) from None


def create_secret_store(selection: str | None = None) -> SecretStore:
    """Create the OS credential store for the configured backend, or fail closed."""
    if selection is None:
        from agent.core.config import get_settings

        selection = get_settings().secret_backend
    if not isinstance(selection, str):
        raise SecretStoreUnavailableError("unsupported secret backend selection")
    backend = _resolve_backend(selection.strip().lower())
    return OsSecretStore(backend)


# --- Redaction --------------------------------------------------------------


def _key_words(key: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", key)
    return [word.casefold() for word in re.split(r"[^A-Za-z0-9]+", spaced) if word]


def is_secret_key_name(key: str) -> bool:
    """Return whether a mapping key names a credential value rather than metadata."""
    if not isinstance(key, str):
        return False
    normalized = "".join(character for character in key.casefold() if character.isalnum())
    if not normalized or not any(part in normalized for part in SECRET_KEY_PARTS):
        return False
    if normalized in SECRET_KEY_PARTS:
        return True
    words = _key_words(key)
    return not (words and words[-1] in _NON_SECRET_KEY_SUFFIXES)


def _merge_known(known_secrets: Collection[str]) -> tuple[str, ...]:
    values: dict[str, None] = {}
    for value in (*known_secrets, *known_secret_values()):
        if isinstance(value, str) and value:
            values[value] = None
    return tuple(sorted(values, key=len, reverse=True))


def _replace_key_value(match: re.Match[str]) -> str:
    quote, key, separator = match.group(1), match.group(2), match.group(3)
    double_quoted, single_quoted, bare = match.group(4), match.group(5), match.group(6)
    if double_quoted is not None:
        return f'{quote}{key}{quote}{separator}"{REDACTED}"'
    if single_quoted is not None:
        return f"{quote}{key}{quote}{separator}'{REDACTED}'"
    if bare is not None and bare.casefold() in _AUTH_SCHEMES:
        return match.group(0)
    return f"{quote}{key}{quote}{separator}{REDACTED}"


def _replace_authorization_header(match: re.Match[str]) -> str:
    prefix, scheme = match.group(1), match.group(2)
    return f"{prefix}{scheme} {REDACTED}"


def _replace_auth_scheme(match: re.Match[str]) -> str:
    scheme, token = match.group(1), match.group(2)
    if token.casefold() in _AUTH_PROSE_WORDS:
        return match.group(0)
    return f"{scheme} {REDACTED}"


def _redact_string(text: str, known_secrets: tuple[str, ...]) -> str:
    result = text
    for secret in known_secrets:
        if secret in result:
            result = result.replace(secret, REDACTED)
    result = _PEM_PRIVATE_KEY.sub(REDACTED, result)
    result = _PEM_PRIVATE_KEY_UNTERMINATED.sub(REDACTED, result)
    result = _AUTHORIZATION_HEADER.sub(_replace_authorization_header, result)
    result = _AUTH_SCHEME_TOKEN.sub(_replace_auth_scheme, result)
    result = _GITHUB_PAT.sub(REDACTED, result)
    result = _GITHUB_TOKEN.sub(REDACTED, result)
    result = _OPENAI_STYLE_KEY.sub(REDACTED, result)
    result = _AWS_ACCESS_KEY_ID.sub(REDACTED, result)
    result = _KEY_VALUE_CREDENTIAL.sub(_replace_key_value, result)
    return result


def _redact_value(value: object, known_secrets: tuple[str, ...]) -> object:
    if isinstance(value, str):
        return _redact_string(value, known_secrets)
    if isinstance(value, dict):
        redacted: dict[object, object] = {}
        for key, item in value.items():
            redacted_key = _redact_string(key, known_secrets) if isinstance(key, str) else key
            if (
                isinstance(key, str)
                and is_secret_key_name(key)
                and item is not None
                and item != ""
                and item != REDACTED
            ):
                redacted[redacted_key] = REDACTED
            else:
                redacted[redacted_key] = _redact_value(item, known_secrets)
        return redacted
    if isinstance(value, list):
        return [_redact_value(item, known_secrets) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item, known_secrets) for item in value)
    return value


def redact(
    value: object,
    *,
    known_secrets: Collection[str] = (),
    strict: bool = False,
) -> object:
    """Redact known secret values and credential patterns from a JSON-like value.

    In normal mode sensitive content is replaced with ``[REDACTED]`` while the
    structure is preserved. In strict mode any sensitive content raises
    ``SensitiveDataError`` instead of silently changing the value.
    """
    secrets = _merge_known(known_secrets)
    redacted = _redact_value(value, secrets)
    if strict and redacted != value:
        raise SensitiveDataError("value contains sensitive data that must not be stored")
    return redacted


# --- Logging coverage -------------------------------------------------------

_STANDARD_RECORD_ATTRIBUTES = frozenset(
    {
        *vars(logging.LogRecord("", logging.INFO, "", 0, "", (), None)),
        "message",
        "asctime",
        "msg",
        "args",
        "exc_text",
        "stack_info",
    }
)


class SecretRedactionFilter(logging.Filter):
    """Redact known secrets and credential patterns from every log record."""

    def __init__(self, name: str = "", *, known_secrets: Collection[str] = ()) -> None:
        super().__init__(name)
        self._known_secrets = tuple(known_secrets)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            secrets = _merge_known(self._known_secrets)
            message = record.getMessage()
            record.msg = _redact_string(message, secrets)
            record.args = None
            if record.exc_info:
                formatted = "".join(traceback.format_exception(*record.exc_info))
                record.exc_text = _redact_string(formatted, secrets)
                record.exc_info = None
            elif record.exc_text:
                record.exc_text = _redact_string(record.exc_text, secrets)
            if record.stack_info:
                record.stack_info = _redact_string(record.stack_info, secrets)
            for key, value in list(record.__dict__.items()):
                if key in _STANDARD_RECORD_ATTRIBUTES:
                    continue
                record.__dict__[key] = _redact_value(value, secrets)
        except Exception:
            # Fail closed: never emit raw content when redaction itself fails.
            record.msg = REDACTED
            record.args = None
            record.exc_info = None
            record.exc_text = REDACTED
            record.stack_info = None
        return True


def install_logging_redaction(
    logger: logging.Logger, *, known_secrets: Collection[str] = ()
) -> SecretRedactionFilter:
    """Install the redaction filter on a logger once and return it."""
    for existing in logger.filters:
        if isinstance(existing, SecretRedactionFilter):
            return existing
    redaction_filter = SecretRedactionFilter(known_secrets=known_secrets)
    logger.addFilter(redaction_filter)
    return redaction_filter
