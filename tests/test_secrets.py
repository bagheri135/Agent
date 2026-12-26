from __future__ import annotations

import io
import logging
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

import agent.secrets as secrets_module
from agent.configuration import (
    AgentConfigurationService,
    ConfigurationValidationError,
)
from agent.core.config import Settings
from agent.db.models import Execution, Task
from agent.db.session import Database
from agent.dispatch import DispatchLayer, TaskSubmission
from agent.lifecycle import AgentLifecycleService
from agent.registry import AgentRegistry
from agent.runtime import AgentRuntime, TaskHandlerRegistry
from agent.schedules import ScheduleService
from agent.secrets import (
    REDACTED,
    InMemorySecretStore,
    OsSecretStore,
    SecretAccessDeniedError,
    SecretNotFoundError,
    SecretRedactionFilter,
    SecretRef,
    SecretStore,
    SecretStoreError,
    SecretStoreUnavailableError,
    SecretValidationError,
    SensitiveDataError,
    clear_known_secrets,
    create_secret_store,
    install_logging_redaction,
    is_secret_key_name,
    known_secret_values,
    redact,
    register_known_secret,
)

ROOT = Path(__file__).resolve().parents[1]
FAKE_VALUE = "fake-secret-value-12345"
FAKE_GITHUB_TOKEN = "ghp_" + "a" * 36
FAKE_OPENAI_KEY = "sk-" + "b" * 32
FAKE_AWS_KEY_ID = "AKIAIOSFODNN7EXAMPLE"
FAKE_AWS_SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
FAKE_PEM = (
    "-----BEGIN PRIVATE KEY-----\n"
    "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC7\n"
    "-----END PRIVATE KEY-----"
)


@pytest.fixture(autouse=True)
def _clear_known_secrets():
    clear_known_secrets()
    yield
    clear_known_secrets()


@pytest.fixture
def database(tmp_path: Path):
    path = tmp_path / "secrets.db"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    db = Database(url)
    try:
        yield db
    finally:
        db.dispose()


def _enabled_agent(database: Database) -> str:
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Secrets Test Agent")
        identifier = str(agent.agent_id)
    with database.session_scope() as session:
        AgentLifecycleService(session).enable_agent(identifier)
    return identifier


class _EchoHandler:
    def validate_input(self, input_document: object) -> None:
        if not isinstance(input_document, dict) or not isinstance(
            input_document.get("message"), str
        ):
            raise ValueError("message is required")

    def execute(self, input_document: object) -> object:
        assert isinstance(input_document, dict)
        return {"echo": input_document["message"]}


class _SecretOutputHandler(_EchoHandler):
    def execute(self, input_document: object) -> object:
        return {"message": "done", "api_key": FAKE_OPENAI_KEY}


class _SecretStringOutputHandler(_EchoHandler):
    def execute(self, input_document: object) -> object:
        return {"echo": f"Authorization: Bearer {FAKE_GITHUB_TOKEN}"}


class _SecretErrorHandler(_EchoHandler):
    def execute(self, input_document: object) -> object:
        raise RuntimeError(f"request failed with password={FAKE_VALUE}")


class _AcceptTaskTypes:
    def validate_input(self, task_type: str, version: int, input_document: object) -> None:
        if task_type != "example.echo" or version != 1:
            raise ValueError("unknown task type")
        if not isinstance(input_document, dict) or "message" not in input_document:
            raise ValueError("invalid input")


def _registry(handler: object | None = None) -> TaskHandlerRegistry:
    registry = TaskHandlerRegistry()
    registry.register("example.echo", 1, handler or _EchoHandler())
    return registry


def _queued_task(database: Database, agent_id: str, registry: TaskHandlerRegistry):
    with database.session_scope() as session:
        return DispatchLayer(session, registry).enqueue(
            TaskSubmission(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": "hello"},
            )
        )


# --- SecretRef --------------------------------------------------------------


def test_secret_ref_validates_name_and_serializes_json() -> None:
    ref = SecretRef("openai.api-key_1")
    assert ref.name == "openai.api-key_1"
    assert ref.to_dict() == {"name": "openai.api-key_1"}
    assert SecretRef.from_dict(ref.to_dict()) == ref
    assert SecretRef.from_json(ref.to_json()) == ref
    assert ref.to_json() == '{"name":"openai.api-key_1"}'
    assert "openai.api-key_1" in str(ref)
    assert "openai.api-key_1" in repr(ref)
    with pytest.raises((AttributeError, TypeError)):
        ref.name = "other"  # type: ignore[misc]


@pytest.mark.parametrize(
    "name",
    [
        "",
        " leading",
        "trailing ",
        "has space",
        "path/like",
        "path\\like",
        "x" * 201,
        "bad\nname",
        123,
        None,
    ],
)
def test_secret_ref_rejects_invalid_names(name: object) -> None:
    with pytest.raises(SecretValidationError):
        SecretRef(name)  # type: ignore[arg-type]


def test_secret_ref_from_dict_rejects_extra_fields() -> None:
    with pytest.raises(SecretValidationError):
        SecretRef.from_dict({"name": "ok", "value": FAKE_VALUE})
    with pytest.raises(SecretValidationError):
        SecretRef.from_json("not json")


# --- In-memory store --------------------------------------------------------


def test_in_memory_store_crud_and_contract() -> None:
    store = InMemorySecretStore()
    assert isinstance(store, SecretStore)
    ref = SecretRef("example.token")
    assert store.exists(ref) is False
    with pytest.raises(SecretNotFoundError):
        store.get(ref)

    store.set(ref, FAKE_VALUE)
    assert store.exists(ref) is True
    assert store.get(ref) == FAKE_VALUE
    assert FAKE_VALUE in known_secret_values()

    store.set(ref, "replacement-value-67890")
    assert store.get(ref) == "replacement-value-67890"

    store.delete(ref)
    store.delete(ref)
    assert store.exists(ref) is False
    with pytest.raises(SecretNotFoundError):
        store.get(ref)


def test_in_memory_store_rejects_invalid_inputs() -> None:
    store = InMemorySecretStore()
    ref = SecretRef("example.token")
    with pytest.raises(SecretValidationError):
        store.set(ref, "")
    with pytest.raises(SecretValidationError):
        store.set(ref, 123)  # type: ignore[arg-type]
    with pytest.raises(SecretValidationError):
        store.set("example.token", FAKE_VALUE)  # type: ignore[arg-type]
    with pytest.raises(SecretValidationError):
        store.get("example.token")  # type: ignore[arg-type]


# --- OS backend selection and error mapping ---------------------------------


def test_os_store_rejects_unapproved_backend() -> None:
    with pytest.raises(SecretStoreUnavailableError):
        OsSecretStore(object(), platform="windows")


def test_backend_selection_rejects_unsupported_and_mismatched_values(monkeypatch) -> None:
    monkeypatch.setattr(secrets_module, "_platform_name", lambda: "windows")
    with pytest.raises(SecretStoreUnavailableError):
        secrets_module._resolve_backend("plaintext")
    with pytest.raises(SecretStoreUnavailableError):
        secrets_module._resolve_backend("file")
    with pytest.raises(SecretStoreUnavailableError):
        secrets_module._resolve_backend("macos")
    with pytest.raises(SecretStoreUnavailableError):
        secrets_module._resolve_backend("linux")


def test_backend_selection_rejects_unapproved_detected_backend(monkeypatch) -> None:
    import keyring
    import keyring.backends.fail

    monkeypatch.setattr(secrets_module, "_platform_name", lambda: "windows")
    monkeypatch.setattr(keyring, "get_keyring", lambda: keyring.backends.fail.Keyring())

    def _unavailable(platform: str) -> type:
        raise SecretStoreUnavailableError("approved OS credential store is not available")

    monkeypatch.setattr(secrets_module, "_approved_backend_class", _unavailable)
    with pytest.raises(SecretStoreUnavailableError):
        secrets_module._resolve_backend("auto")


def test_create_secret_store_fails_closed_when_unavailable(monkeypatch) -> None:
    def _unavailable(selection: str) -> object:
        raise SecretStoreUnavailableError("approved OS credential store is not available")

    monkeypatch.setattr(secrets_module, "_resolve_backend", _unavailable)
    with pytest.raises(SecretStoreUnavailableError):
        create_secret_store("auto")


def test_os_store_maps_backend_errors_without_leaking_raw_exception(monkeypatch) -> None:
    import keyring.errors

    monkeypatch.setattr(secrets_module, "_is_approved_backend", lambda backend, platform: True)

    class _Backend:
        def __init__(self, error: Exception | None = None, value: str | None = None) -> None:
            self.error = error
            self.value = value

        def set_password(self, service: str, username: str, password: str) -> None:
            if self.error is not None:
                raise self.error

        def get_password(self, service: str, username: str) -> str | None:
            if self.error is not None:
                raise self.error
            return self.value

        def delete_password(self, service: str, username: str) -> None:
            if self.error is not None:
                raise self.error

    ref = SecretRef("example.token")

    locked = OsSecretStore(_Backend(keyring.errors.KeyringLocked("locked")), platform="windows")
    with pytest.raises(SecretStoreUnavailableError):
        locked.get(ref)

    missing = OsSecretStore(_Backend(keyring.errors.NoKeyringError("none")), platform="windows")
    with pytest.raises(SecretStoreUnavailableError):
        missing.set(ref, FAKE_VALUE)

    denied = OsSecretStore(_Backend(PermissionError("denied")), platform="windows")
    with pytest.raises(SecretAccessDeniedError):
        denied.get(ref)

    failed = OsSecretStore(
        _Backend(keyring.errors.PasswordSetError("raw backend detail")), platform="windows"
    )
    with pytest.raises(SecretStoreError) as excinfo:
        failed.set(ref, FAKE_VALUE)
    assert "raw backend detail" not in str(excinfo.value)
    assert excinfo.value.__cause__ is None

    unknown = OsSecretStore(_Backend(RuntimeError("raw backend detail")), platform="windows")
    with pytest.raises(SecretStoreError) as excinfo:
        unknown.get(ref)
    assert "raw backend detail" not in str(excinfo.value)
    assert excinfo.value.__cause__ is None

    absent = OsSecretStore(_Backend(value=None), platform="windows")
    with pytest.raises(SecretNotFoundError):
        absent.get(ref)
    assert absent.exists(ref) is False

    idempotent = OsSecretStore(
        _Backend(keyring.errors.PasswordDeleteError("missing")), platform="windows"
    )
    idempotent.delete(ref)

    working = OsSecretStore(_Backend(value=FAKE_VALUE), platform="windows")
    assert working.get(ref) == FAKE_VALUE
    assert working.exists(ref) is True
    working.set(ref, FAKE_VALUE)
    working.delete(ref)


def test_native_os_backend_round_trip_when_available() -> None:
    try:
        store = create_secret_store()
    except SecretStoreUnavailableError:
        pytest.skip("no approved OS credential store in this environment")
    ref = SecretRef(f"agent.test.{uuid4().hex}")
    store.set(ref, FAKE_VALUE)
    try:
        assert store.exists(ref) is True
        assert store.get(ref) == FAKE_VALUE
    finally:
        store.delete(ref)
    assert store.exists(ref) is False
    with pytest.raises(SecretNotFoundError):
        store.get(ref)
    store.delete(ref)


def test_known_secret_registry_keeps_short_values() -> None:
    register_known_secret("abc")
    register_known_secret("x")
    assert "abc" in known_secret_values()
    assert "x" in known_secret_values()
    assert redact("value abc and x here") == f"value {REDACTED} and {REDACTED} here"


def test_in_memory_store_registers_short_values() -> None:
    store = InMemorySecretStore()
    ref = SecretRef("example.short")
    store.set(ref, "abc")
    assert "abc" in known_secret_values()
    assert redact("value abc here") == f"value {REDACTED} here"


def test_known_secret_registry_keeps_more_than_256_values() -> None:
    values = [f"secret-value-{index:04d}" for index in range(300)]
    for value in values:
        register_known_secret(value)
    assert len(known_secret_values()) == 300
    for value in (values[0], values[150], values[-1]):
        assert redact(f"payload {value}") == f"payload {REDACTED}"


def _install_fake_secretstorage(monkeypatch):
    import sys
    import types

    package = types.ModuleType("secretstorage")
    errors = types.ModuleType("secretstorage.exceptions")

    class SecretStorageException(Exception):
        pass

    class SecretServiceNotAvailableException(SecretStorageException):
        pass

    class LockedException(SecretStorageException):
        pass

    class PromptDismissedException(SecretStorageException):
        pass

    class ItemNotFoundException(SecretStorageException):
        pass

    errors.SecretStorageException = SecretStorageException
    errors.SecretServiceNotAvailableException = SecretServiceNotAvailableException
    errors.LockedException = LockedException
    errors.PromptDismissedException = PromptDismissedException
    errors.ItemNotFoundException = ItemNotFoundException
    package.exceptions = errors
    monkeypatch.setitem(sys.modules, "secretstorage", package)
    monkeypatch.setitem(sys.modules, "secretstorage.exceptions", errors)
    return errors


def test_os_store_maps_secretstorage_errors(monkeypatch) -> None:
    errors = _install_fake_secretstorage(monkeypatch)
    monkeypatch.setattr(secrets_module, "_is_approved_backend", lambda backend, platform: True)

    class _Backend:
        def __init__(self, error: Exception) -> None:
            self.error = error

        def set_password(self, service: str, username: str, password: str) -> None:
            raise self.error

        def get_password(self, service: str, username: str) -> str | None:
            raise self.error

        def delete_password(self, service: str, username: str) -> None:
            raise self.error

    ref = SecretRef("example.token")

    unavailable = OsSecretStore(
        _Backend(errors.SecretServiceNotAvailableException("no daemon")), platform="linux"
    )
    with pytest.raises(SecretStoreUnavailableError) as excinfo:
        unavailable.set(ref, FAKE_VALUE)
    assert "no daemon" not in str(excinfo.value)
    assert excinfo.value.__cause__ is None

    locked = OsSecretStore(_Backend(errors.LockedException("locked")), platform="linux")
    with pytest.raises(SecretStoreUnavailableError):
        locked.get(ref)

    dismissed = OsSecretStore(
        _Backend(errors.PromptDismissedException("dismissed")), platform="linux"
    )
    with pytest.raises(SecretAccessDeniedError):
        dismissed.set(ref, FAKE_VALUE)

    missing = OsSecretStore(_Backend(errors.ItemNotFoundException("missing")), platform="linux")
    with pytest.raises(SecretNotFoundError):
        missing.get(ref)
    missing.delete(ref)
    assert missing.exists(ref) is False

    generic = OsSecretStore(_Backend(errors.SecretStorageException("raw detail")), platform="linux")
    with pytest.raises(SecretStoreError) as excinfo:
        generic.get(ref)
    assert "raw detail" not in str(excinfo.value)


def test_resolve_backend_fails_closed_when_probe_reports_unavailable(monkeypatch) -> None:
    errors = _install_fake_secretstorage(monkeypatch)
    import keyring

    class _UnavailableBackend:
        def get_password(self, service: str, username: str) -> str | None:
            raise errors.SecretServiceNotAvailableException("no daemon")

    monkeypatch.setattr(secrets_module, "_platform_name", lambda: "linux")
    monkeypatch.setattr(secrets_module, "_is_approved_backend", lambda backend, platform: True)
    monkeypatch.setattr(keyring, "get_keyring", lambda: _UnavailableBackend())
    with pytest.raises(SecretStoreUnavailableError):
        secrets_module._resolve_backend("auto")


def test_resolve_backend_accepts_available_probe(monkeypatch) -> None:
    import keyring

    class _AvailableBackend:
        def get_password(self, service: str, username: str) -> str | None:
            return None

    backend = _AvailableBackend()
    monkeypatch.setattr(secrets_module, "_platform_name", lambda: "linux")
    monkeypatch.setattr(secrets_module, "_is_approved_backend", lambda candidate, platform: True)
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    assert secrets_module._resolve_backend("auto") is backend


def test_password_delete_error_is_idempotent_only_for_delete(monkeypatch) -> None:
    import keyring.errors

    monkeypatch.setattr(secrets_module, "_is_approved_backend", lambda backend, platform: True)

    class _Backend:
        def set_password(self, service: str, username: str, password: str) -> None:
            raise keyring.errors.PasswordDeleteError("delete-only error")

        def get_password(self, service: str, username: str) -> str | None:
            raise keyring.errors.PasswordDeleteError("delete-only error")

        def delete_password(self, service: str, username: str) -> None:
            raise keyring.errors.PasswordDeleteError("delete-only error")

    store = OsSecretStore(_Backend(), platform="windows")
    ref = SecretRef("example.token")

    store.delete(ref)

    with pytest.raises(SecretStoreError) as excinfo:
        store.get(ref)
    assert not isinstance(excinfo.value, SecretNotFoundError)
    assert "delete-only error" not in str(excinfo.value)

    with pytest.raises(SecretStoreError) as excinfo:
        store.exists(ref)
    assert not isinstance(excinfo.value, SecretNotFoundError)
    assert "delete-only error" not in str(excinfo.value)


def test_password_delete_error_during_probe_is_not_accepted_as_available(monkeypatch) -> None:
    import keyring
    import keyring.errors

    class _Backend:
        def get_password(self, service: str, username: str) -> str | None:
            raise keyring.errors.PasswordDeleteError("delete-only error")

    monkeypatch.setattr(secrets_module, "_platform_name", lambda: "windows")
    monkeypatch.setattr(secrets_module, "_is_approved_backend", lambda backend, platform: True)
    monkeypatch.setattr(keyring, "get_keyring", lambda: _Backend())
    with pytest.raises(SecretStoreError):
        secrets_module._resolve_backend("auto")


def test_item_not_found_error_is_read_side_missing(monkeypatch) -> None:
    errors = _install_fake_secretstorage(monkeypatch)
    import keyring

    monkeypatch.setattr(secrets_module, "_is_approved_backend", lambda backend, platform: True)

    class _Backend:
        def set_password(self, service: str, username: str, password: str) -> None:
            raise errors.ItemNotFoundException("missing")

        def get_password(self, service: str, username: str) -> str | None:
            raise errors.ItemNotFoundException("missing")

        def delete_password(self, service: str, username: str) -> None:
            raise errors.ItemNotFoundException("missing")

    store = OsSecretStore(_Backend(), platform="linux")
    ref = SecretRef("example.token")
    with pytest.raises(SecretNotFoundError):
        store.get(ref)
    assert store.exists(ref) is False
    store.delete(ref)

    monkeypatch.setattr(secrets_module, "_platform_name", lambda: "linux")
    monkeypatch.setattr(keyring, "get_keyring", lambda: _Backend())
    assert isinstance(secrets_module._resolve_backend("auto"), _Backend)


def test_bearer_and_basic_redact_short_values() -> None:
    for text, secret in (
        ("Bearer abc", "abc"),
        ("Bearer x", "x"),
        ("bearer ab", "ab"),
        ("Basic dXNlcjpw", "dXNlcjpw"),
        ("Basic ab", "ab"),
        ("Authorization: Bearer a1", "a1"),
        ("Authorization: Basic xyz", "xyz"),
    ):
        redacted = redact(text)
        assert isinstance(redacted, str)
        assert secret not in redacted
        assert REDACTED in redacted


def test_authorization_header_redacts_prose_words() -> None:
    for text, expected in (
        ("Authorization: Bearer token", "Authorization: Bearer [REDACTED]"),
        ("Authorization: Bearer a", "Authorization: Bearer [REDACTED]"),
        ("Authorization: Basic auth", "Authorization: Basic [REDACTED]"),
        ("authorization: bearer x", "authorization: bearer [REDACTED]"),
    ):
        assert redact(text) == expected


def test_authorization_header_strict_mode_raises() -> None:
    for text in (
        "Authorization: Bearer token",
        "Authorization: Bearer a",
        "Authorization: Basic auth",
        "authorization: bearer x",
    ):
        with pytest.raises(SensitiveDataError):
            redact(text, strict=True)


def test_bearer_and_basic_preserve_ordinary_prose() -> None:
    for text in (
        "the bearer of bad news",
        "Basic needs must be met",
        "Bearer token is required",
        "Basic auth is required",
        "Bearer",
        "Basic.",
    ):
        assert redact(text) == text


# --- Redaction --------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        (f"Authorization: Bearer {FAKE_GITHUB_TOKEN}", FAKE_GITHUB_TOKEN),
        ("password=hunter2pass", "hunter2pass"),
        ("passwd: hunter2pass", "hunter2pass"),
        ("token=abc123xyz", "abc123xyz"),
        (f"api_key={FAKE_OPENAI_KEY}", FAKE_OPENAI_KEY),
        ("apikey=abc123xyz", "abc123xyz"),
        (FAKE_AWS_KEY_ID, FAKE_AWS_KEY_ID),
        (f"aws_secret_access_key={FAKE_AWS_SECRET}", FAKE_AWS_SECRET),
        (FAKE_GITHUB_TOKEN, FAKE_GITHUB_TOKEN),
        ("github_pat_" + "c" * 30, "github_pat_" + "c" * 30),
        (FAKE_OPENAI_KEY, FAKE_OPENAI_KEY),
        (FAKE_PEM, "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC7"),
        ("secret=topsecretvalue", "topsecretvalue"),
        ("credential=abc123xyz", "abc123xyz"),
        ("access_key=abc123xyz", "abc123xyz"),
        ('{"password": "hunter2pass"}', "hunter2pass"),
        ("Authorization: Basic dXNlcjpwYXNzd29yZA==", "dXNlcjpwYXNzd29yZA=="),
    ],
)
def test_redaction_covers_mandatory_patterns(text: str, secret: str) -> None:
    redacted = redact(text)
    assert isinstance(redacted, str)
    assert secret not in redacted
    assert REDACTED in redacted


@pytest.mark.parametrize(
    "text",
    [
        "hello world",
        "token_count=5",
        "the password policy is strict",
        "Authorization header is required",
        "message=hello",
        "task_type=example.echo",
    ],
)
def test_redaction_preserves_non_sensitive_text(text: str) -> None:
    assert redact(text) == text


def test_redaction_of_known_secrets_and_structure_preserved() -> None:
    register_known_secret(FAKE_VALUE)
    document = {
        "message": f"value is {FAKE_VALUE}",
        "nested": [1, FAKE_VALUE, {"note": f"again {FAKE_VALUE}"}],
        "flag": True,
        "count": 3,
    }
    redacted = redact(document)
    assert isinstance(redacted, dict)
    assert redacted["message"] == f"value is {REDACTED}"
    assert redacted["nested"][0] == 1
    assert redacted["nested"][1] == REDACTED
    assert redacted["nested"][2]["note"] == f"again {REDACTED}"
    assert redacted["flag"] is True
    assert redacted["count"] == 3
    assert FAKE_VALUE not in str(redacted)

    explicit = redact(f"value is {FAKE_VALUE}", known_secrets=[FAKE_VALUE])
    assert explicit == f"value is {REDACTED}"


def test_redaction_handles_secret_like_keys_and_metadata_keys() -> None:
    assert is_secret_key_name("password") is True
    assert is_secret_key_name("api_key") is True
    assert is_secret_key_name("db_password") is True
    assert is_secret_key_name("token_count") is False
    assert is_secret_key_name("secret_name") is False
    assert is_secret_key_name("message") is False

    redacted = redact({"password": "hunter2pass", "token_count": 5, "secret_name": "my-secret"})
    assert redacted == {
        "password": REDACTED,
        "token_count": 5,
        "secret_name": "my-secret",
    }


def test_strict_redaction_raises_instead_of_silently_changing_data() -> None:
    assert redact({"message": "hello"}, strict=True) == {"message": "hello"}
    with pytest.raises(SensitiveDataError):
        redact({"message": f"token={FAKE_VALUE}"}, strict=True)
    with pytest.raises(SensitiveDataError):
        redact({"password": "hunter2pass"}, strict=True)
    with pytest.raises(SensitiveDataError):
        redact([FAKE_GITHUB_TOKEN], strict=True)


# --- Logging coverage -------------------------------------------------------


def _capturing_logger(name: str, fmt: str = "%(message)s") -> tuple[logging.Logger, io.StringIO]:
    logger = logging.getLogger(name)
    logger.handlers.clear()
    logger.filters.clear()
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter(fmt))
    logger.addHandler(handler)
    return logger, stream


def test_logging_filter_redacts_message_args_and_extra() -> None:
    register_known_secret(FAKE_VALUE)
    logger, stream = _capturing_logger("agent.test.secrets.message")
    install_logging_redaction(logger)

    logger.info("token=%s", FAKE_GITHUB_TOKEN)
    logger.info("known value %s", FAKE_VALUE)
    logger.info("payload %s", {"password": "hunter2pass"})
    logger.info("api_key=%s", FAKE_OPENAI_KEY)

    output = stream.getvalue()
    assert FAKE_GITHUB_TOKEN not in output
    assert FAKE_VALUE not in output
    assert "hunter2pass" not in output
    assert FAKE_OPENAI_KEY not in output
    assert output.count(REDACTED) >= 4

    extra_logger, extra_stream = _capturing_logger(
        "agent.test.secrets.extra", "%(message)s %(api_key)s"
    )
    install_logging_redaction(extra_logger)
    extra_logger.info("done", extra={"api_key": FAKE_OPENAI_KEY})
    extra_output = extra_stream.getvalue()
    assert FAKE_OPENAI_KEY not in extra_output
    assert REDACTED in extra_output


def test_logging_filter_redacts_exception_and_traceback() -> None:
    logger, stream = _capturing_logger("agent.test.secrets.exception")
    install_logging_redaction(logger)

    try:
        raise RuntimeError(f"request failed with password={FAKE_VALUE}")
    except RuntimeError:
        logger.exception("handler failed with token=%s", FAKE_GITHUB_TOKEN)

    output = stream.getvalue()
    assert FAKE_VALUE not in output
    assert FAKE_GITHUB_TOKEN not in output
    assert "Traceback" in output
    assert REDACTED in output


def test_logging_filter_fails_closed_when_redaction_itself_fails(monkeypatch) -> None:
    logger, stream = _capturing_logger("agent.test.secrets.failclosed")
    install_logging_redaction(logger)

    def _broken(text: str, known: tuple[str, ...]) -> str:
        raise RuntimeError("redaction failed")

    monkeypatch.setattr(secrets_module, "_redact_string", _broken)
    try:
        raise RuntimeError(f"password={FAKE_VALUE}")
    except RuntimeError:
        logger.exception("failed with token=%s", FAKE_GITHUB_TOKEN)

    output = stream.getvalue()
    assert FAKE_VALUE not in output
    assert FAKE_GITHUB_TOKEN not in output
    assert REDACTED in output


def test_recovery_logger_has_redaction_filter_installed() -> None:
    from agent import recovery

    assert any(isinstance(item, SecretRedactionFilter) for item in recovery.logger.filters)


# --- Persistence boundaries -------------------------------------------------


def test_dispatch_rejects_task_input_with_secret(database) -> None:
    agent_id = _enabled_agent(database)
    with database.session_scope() as session:
        layer = DispatchLayer(session, _AcceptTaskTypes())
        with pytest.raises(SensitiveDataError):
            layer.enqueue(
                TaskSubmission(
                    agent_id=agent_id,
                    task_type="example.echo",
                    task_type_version=1,
                    input_document={"message": "hello", "api_key": FAKE_OPENAI_KEY},
                )
            )
        with pytest.raises(SensitiveDataError):
            layer.enqueue(
                TaskSubmission(
                    agent_id=agent_id,
                    task_type="example.echo",
                    task_type_version=1,
                    input_document={"message": f"Authorization: Bearer {FAKE_GITHUB_TOKEN}"},
                )
            )
        created = layer.enqueue(
            TaskSubmission(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": "hello", "token_count": 5},
            )
        )
    assert created.input_document == {"message": "hello", "token_count": 5}


def test_schedule_rejects_input_with_secret(database) -> None:
    agent_id = _enabled_agent(database)
    with database.session_scope() as session:
        service = ScheduleService(session)
        with pytest.raises(SensitiveDataError):
            service.create_schedule(
                agent_id=agent_id,
                task_type="example.echo",
                task_type_version=1,
                input_document={"message": f"password={FAKE_VALUE}"},
                schedule_kind="interval",
                trigger_document={
                    "every_seconds": 300,
                    "start_at": "2026-12-22T12:00:00+00:00",
                },
            )
        created = service.create_schedule(
            agent_id=agent_id,
            task_type="example.echo",
            task_type_version=1,
            input_document={"message": "hello"},
            schedule_kind="interval",
            trigger_document={
                "every_seconds": 300,
                "start_at": "2026-12-22T12:00:00+00:00",
            },
        )
    assert created.input_document == {"message": "hello"}


def test_runtime_rejects_secret_in_task_output(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry(_SecretOutputHandler())
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        result = AgentRuntime(session, registry).run(queued.task_id)

    assert result.status == "failed"
    assert result.error_kind == "output_invalid"
    assert result.error_type == "SensitiveDataError"
    assert result.output_document is None
    with database.session_scope() as session:
        task = session.get(Task, str(queued.task_id))
        assert task is not None
        assert task.status == "failed"
        assert task.output_document is None
        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        assert execution.state == "failed"
        assert execution.result_document is None
        assert execution.error_document is not None
        assert FAKE_OPENAI_KEY not in str(execution.error_document)


def test_runtime_rejects_secret_pattern_in_task_output_string(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry(_SecretStringOutputHandler())
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        result = AgentRuntime(session, registry).run(queued.task_id)

    assert result.status == "failed"
    assert result.error_kind == "output_invalid"
    with database.session_scope() as session:
        task = session.get(Task, str(queued.task_id))
        assert task is not None
        assert task.output_document is None
        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        assert execution.result_document is None
        assert FAKE_GITHUB_TOKEN not in str(execution.error_document)


def test_runtime_error_document_never_contains_secret(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry(_SecretErrorHandler())
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        result = AgentRuntime(session, registry).run(queued.task_id)

    assert result.status == "failed"
    assert result.error_message == "Task Handler execution failed"
    assert FAKE_VALUE not in str(result.error_message)
    with database.session_scope() as session:
        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        assert execution.error_document is not None
        assert execution.error_document["message"] == "Task Handler execution failed"
        assert FAKE_VALUE not in str(execution.error_document)
        assert execution.result_document is None


def test_runtime_persists_clean_output(database) -> None:
    agent_id = _enabled_agent(database)
    registry = _registry()
    queued = _queued_task(database, agent_id, registry)

    with database.session_scope() as session:
        result = AgentRuntime(session, registry).run(queued.task_id)

    assert result.status == "succeeded"
    assert result.output_document == {"echo": "hello"}
    with database.session_scope() as session:
        task = session.get(Task, str(queued.task_id))
        assert task is not None
        assert task.output_document == {"echo": "hello"}
        execution = session.get(Execution, str(result.execution_id))
        assert execution is not None
        assert execution.result_document == {"echo": "hello"}


# --- Configuration coordination and settings --------------------------------


def test_agent_configuration_still_rejects_raw_credentials(database) -> None:
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Config Agent")
        identifier = str(agent.agent_id)
    with database.session_scope() as session:
        service = AgentConfigurationService(session)
        with pytest.raises(ConfigurationValidationError) as excinfo:
            service.update_configuration(
                identifier,
                expected_revision=1,
                document={
                    "execution_mode": "model_assisted",
                    "model_provider": {
                        "provider": "example",
                        "model": "example-model",
                        "parameters": {"api_key": "redacted"},
                    },
                },
            )
        assert any(
            issue.rule_id == "secrets.raw_credentials_forbidden" for issue in excinfo.value.issues
        )


def test_agent_configuration_rejects_secret_like_values_in_string_fields(database) -> None:
    with database.session_scope() as session:
        agent = AgentRegistry(session).register_agent("Config Secret Agent")
        identifier = str(agent.agent_id)
    with database.session_scope() as session:
        service = AgentConfigurationService(session)
        for provider, model in (
            (FAKE_OPENAI_KEY, "example-model"),
            ("example", f"password={FAKE_VALUE}"),
            ("example", FAKE_GITHUB_TOKEN),
        ):
            with pytest.raises(SensitiveDataError):
                service.update_configuration(
                    identifier,
                    expected_revision=1,
                    document={
                        "execution_mode": "model_assisted",
                        "model_provider": {"provider": provider, "model": model},
                    },
                )
    with database.session_scope() as session:
        record = AgentConfigurationService(session).get_configuration(identifier)
    assert record.revision == 1
    assert "model_provider" not in record.document
    assert FAKE_OPENAI_KEY not in str(record.document)
    assert FAKE_GITHUB_TOKEN not in str(record.document)
    assert FAKE_VALUE not in str(record.document)

    with database.session_scope() as session:
        updated = AgentConfigurationService(session).update_configuration(
            identifier,
            expected_revision=1,
            document={
                "execution_mode": "model_assisted",
                "model_provider": {"provider": "example", "model": "example-model"},
            },
        )
    assert updated.revision == 2
    assert updated.document["model_provider"]["provider"] == "example"
    assert updated.document["model_provider"]["model"] == "example-model"


def test_secret_backend_setting_defaults_to_auto(monkeypatch) -> None:
    monkeypatch.delenv("AGENT_SECRET_BACKEND", raising=False)
    settings = Settings(_env_file=None)
    assert settings.secret_backend == "auto"
    assert Settings(_env_file=None, secret_backend="windows").secret_backend == "windows"
    with pytest.raises(ValueError):
        Settings(_env_file=None, secret_backend="plaintext")
