"""Validated, revisioned per-Agent configuration persistence."""

import json
import math
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session

from agent.db.models import Agent, AgentConfig
from agent.registry import AgentNotFoundError, _validate_agent_id

SUPPORTED_SCHEMA_VERSION = 1
_EXECUTION_MODES = {"deterministic", "model_assisted", "mixed"}
_CONFIGURATION_KEYS = {
    "execution_mode",
    "model_provider",
    "capabilities",
    "permissions",
    "task_defaults",
}
_TASK_DEFAULT_KEYS = {"priority", "max_attempts", "timeout_seconds"}
_SECRET_KEY_PARTS = {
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


@dataclass(frozen=True, slots=True)
class ConfigurationIssue:
    """A safe validation issue that never includes the rejected value."""

    field_path: str
    rule_id: str


class AgentConfigurationError(Exception):
    """Base class for configuration-domain errors."""


class ConfigurationValidationError(AgentConfigurationError, ValueError):
    """Raised when a complete configuration document fails validation."""

    def __init__(self, issues: list[ConfigurationIssue]) -> None:
        self.issues = tuple(issues)
        summary = ", ".join(f"{item.field_path}:{item.rule_id}" for item in self.issues)
        super().__init__(f"configuration validation failed ({summary})")


class ConfigurationRevisionConflictError(AgentConfigurationError):
    """Raised when the caller's expected revision is no longer current."""


class ConfigurationReadOnlyError(AgentConfigurationError):
    """Raised when an archived Agent configuration is modified."""


@dataclass(frozen=True, slots=True)
class AgentConfigurationRecord:
    """Immutable configuration read model, including its authoritative envelope."""

    agent_id: UUID
    schema_version: int
    revision: int
    document: dict[str, Any]
    updated_at: datetime


def _issue(issues: list[ConfigurationIssue], path: str, rule: str) -> None:
    issues.append(ConfigurationIssue(path, rule))


def _non_empty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def _valid_identifier(value: object) -> bool:
    return (
        _non_empty_string(value)
        and isinstance(value, str)
        and not any(
            character.isspace()
            or unicodedata.category(character) in {"Cc", "Cf"}
            for character in value
        )
    )


def _is_secret_key(key: str) -> bool:
    normalized = "".join(character for character in key.casefold() if character.isalnum())
    return any(part in normalized for part in _SECRET_KEY_PARTS)


def _validate_json_value(
    value: object,
    path: str,
    issues: list[ConfigurationIssue],
    *,
    depth: int = 0,
) -> None:
    if depth > 12:
        _issue(issues, path, "json.maximum_depth")
    elif value is None:
        _issue(issues, path, "json.null_not_allowed")
    elif isinstance(value, bool | int):
        return
    elif isinstance(value, str):
        _issue(issues, path, "json.string_parameter_not_allowed")
    elif isinstance(value, float):
        if not math.isfinite(value):
            _issue(issues, path, "json.non_finite_number")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_value(item, f"{path}[{index}]", issues, depth=depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                _issue(issues, path, "json.object_keys_must_be_strings")
                continue
            if _is_secret_key(key):
                _issue(issues, path, "secrets.raw_credentials_forbidden")
            else:
                _validate_json_value(item, path, issues, depth=depth + 1)
    else:
        _issue(issues, path, "json.value_not_supported")


def _validate_document(document: object) -> dict[str, Any]:
    issues: list[ConfigurationIssue] = []
    if not isinstance(document, Mapping):
        raise ConfigurationValidationError(
            [ConfigurationIssue("$", "document.must_be_object")]
        )

    supplied = dict(document)
    for key in supplied:
        if not isinstance(key, str) or key not in _CONFIGURATION_KEYS:
            _issue(issues, "$", "document.unknown_key")

    execution_mode = supplied.get("execution_mode", "deterministic")
    if not isinstance(execution_mode, str) or execution_mode not in _EXECUTION_MODES:
        _issue(issues, "execution_mode", "execution_mode.unsupported")
        execution_mode = "deterministic"

    normalized: dict[str, Any] = {
        "execution_mode": execution_mode,
        "capabilities": [],
        "permissions": [],
        "task_defaults": {},
    }

    if "model_provider" in supplied:
        provider = supplied["model_provider"]
        if execution_mode == "deterministic":
            _issue(issues, "model_provider", "model_provider.forbidden_for_deterministic")
        if not isinstance(provider, dict):
            _issue(issues, "model_provider", "model_provider.must_be_object")
        else:
            allowed_provider_keys = {"provider", "model", "parameters"}
            for key in provider:
                if key not in allowed_provider_keys:
                    _issue(issues, "model_provider", "model_provider.unknown_key")
            for key in ("provider", "model"):
                if not _non_empty_string(provider.get(key)):
                    _issue(issues, f"model_provider.{key}", "model_provider.required_string")
            parameters = provider.get("parameters", {})
            if not isinstance(parameters, dict):
                _issue(
                    issues,
                    "model_provider.parameters",
                    "model_provider.parameters_must_be_object",
                )
            else:
                _validate_json_value(parameters, "model_provider.parameters", issues)
            normalized["model_provider"] = {
                "provider": provider.get("provider"),
                "model": provider.get("model"),
                "parameters": parameters,
            }

    capabilities = supplied.get("capabilities", [])
    if not isinstance(capabilities, list):
        _issue(issues, "capabilities", "capabilities.must_be_list")
    else:
        seen: set[str] = set()
        for index, capability in enumerate(capabilities):
            path = f"capabilities[{index}]"
            if not _valid_identifier(capability):
                _issue(issues, path, "capabilities.identifier_required")
                continue
            if capability in seen:
                _issue(issues, path, "capabilities.duplicate")
            seen.add(capability)
        normalized["capabilities"] = list(capabilities)

    permissions = supplied.get("permissions", [])
    if not isinstance(permissions, list):
        _issue(issues, "permissions", "permissions.must_be_list")
    elif permissions:
        # Grant schema, authorization provenance, and approval belong to Phase 6.
        # Until that contract exists, accepting a non-empty grant list would fail open.
        _issue(issues, "permissions", "permissions.grant_contract_deferred")

    task_defaults = supplied.get("task_defaults", {})
    if not isinstance(task_defaults, dict):
        _issue(issues, "task_defaults", "task_defaults.must_be_object")
    else:
        for key, value in task_defaults.items():
            if key not in _TASK_DEFAULT_KEYS:
                _issue(issues, "task_defaults", "task_defaults.unknown_key")
                continue
            if key == "priority" and (
                not isinstance(value, int)
                or isinstance(value, bool)
                or not 1 <= value <= 5
            ):
                _issue(issues, f"task_defaults.{key}", "task_defaults.out_of_range")
            elif key == "max_attempts" and (
                not isinstance(value, int)
                or isinstance(value, bool)
                or not 1 <= value <= 10
            ):
                _issue(issues, f"task_defaults.{key}", "task_defaults.out_of_range")
            elif key == "timeout_seconds" and (
                not isinstance(value, int)
                or isinstance(value, bool)
                or not 1 <= value <= 86400
            ):
                _issue(issues, f"task_defaults.{key}", "task_defaults.out_of_range")
        normalized["task_defaults"] = dict(task_defaults)

    if issues:
        raise ConfigurationValidationError(issues)

    return json.loads(json.dumps(normalized, allow_nan=False))


class AgentConfigurationService:
    """Read and atomically replace one Agent's complete configuration document.

    The service uses a caller-owned Session. The caller must wrap writes in
    Database.session_scope(); this service never commits or closes the Session.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_configuration(self, agent_id: UUID | str) -> AgentConfigurationRecord:
        """Read the current configuration without changing revision or timestamps."""
        identifier = _validate_agent_id(agent_id)
        row = self._session.execute(
            select(Agent, AgentConfig)
            .join(AgentConfig, AgentConfig.agent_id == Agent.config_id)
            .where(Agent.agent_id == identifier)
        ).one_or_none()
        if row is None:
            raise AgentNotFoundError("Agent was not found")
        agent, config = row
        if config.schema_version != SUPPORTED_SCHEMA_VERSION:
            raise ConfigurationValidationError(
                [ConfigurationIssue("schema_version", "schema.unsupported_version")]
            )
        document = _validate_document(config.config_document)
        return AgentConfigurationRecord(
            agent_id=UUID(agent.agent_id),
            schema_version=config.schema_version,
            revision=config.revision,
            document=document,
            updated_at=config.updated_at,
        )

    def update_configuration(
        self,
        agent_id: UUID | str,
        *,
        expected_revision: int,
        document: object,
    ) -> AgentConfigurationRecord:
        """Validate and atomically replace the full document using revision CAS."""
        identifier = _validate_agent_id(agent_id)
        if (
            not isinstance(expected_revision, int)
            or isinstance(expected_revision, bool)
            or expected_revision < 1
        ):
            raise ConfigurationValidationError(
                [ConfigurationIssue("expected_revision", "revision.must_be_positive_integer")]
            )
        normalized = _validate_document(document)

        row = self._session.execute(
            select(Agent, AgentConfig)
            .join(AgentConfig, AgentConfig.agent_id == Agent.config_id)
            .where(Agent.agent_id == identifier)
        ).one_or_none()
        if row is None:
            raise AgentNotFoundError("Agent was not found")
        agent, config = row
        if agent.status == "archived":
            raise ConfigurationReadOnlyError("archived Agent configurations are read-only")
        if config.schema_version != SUPPORTED_SCHEMA_VERSION:
            raise ConfigurationValidationError(
                [ConfigurationIssue("schema_version", "schema.unsupported_version")]
            )
        if config.revision != expected_revision:
            raise ConfigurationRevisionConflictError("expected configuration revision is stale")

        now = max(
            datetime.now(UTC),
            agent.updated_at + timedelta(microseconds=1),
            config.updated_at + timedelta(microseconds=1),
        )
        expected_config = exists(
            select(1).where(
                AgentConfig.agent_id == Agent.agent_id,
                AgentConfig.revision == expected_revision,
            )
        )

        # The savepoint prevents a caller that catches a conflict from committing
        # only the Agent timestamp update without the matching configuration update.
        with self._session.begin_nested():
            agent_result = self._session.execute(
                update(Agent)
                .where(
                    Agent.agent_id == identifier,
                    Agent.status != "archived",
                    expected_config,
                )
                .values(updated_at=now)
            )
            if agent_result.rowcount != 1:
                current_status = self._session.scalar(
                    select(Agent.status).where(Agent.agent_id == identifier)
                )
                if current_status == "archived":
                    raise ConfigurationReadOnlyError(
                        "archived Agent configurations are read-only"
                    )
                raise ConfigurationRevisionConflictError(
                    "expected configuration revision is stale"
                )

            config_result = self._session.execute(
                update(AgentConfig)
                .where(
                    AgentConfig.agent_id == identifier,
                    AgentConfig.revision == expected_revision,
                )
                .values(
                    config_document=normalized,
                    revision=expected_revision + 1,
                    updated_at=now,
                )
            )
            if config_result.rowcount != 1:
                raise ConfigurationRevisionConflictError(
                    "expected configuration revision is stale"
                )

        return self.get_configuration(identifier)
