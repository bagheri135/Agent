"""Explicit metadata registry for trusted core Tools.

This module records Tool contracts and implementations. It does not authorize or invoke
Tools; permission enforcement and the invocation gateway are separate security boundaries.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class ToolRegistryError(Exception):
    """Base class for Tool Registry errors."""


class ToolRegistrationError(ToolRegistryError, ValueError):
    """Raised when a Tool declaration or implementation is invalid."""


class DuplicateToolError(ToolRegistryError):
    """Raised when a Tool version is already registered."""


class ToolNotRegisteredError(ToolRegistryError, LookupError):
    """Raised when an exact Tool version is not registered."""


class ToolOperationClass(StrEnum):
    """Security classification declared by a trusted core Tool."""

    AUTOMATICALLY_PERMITTED = "automatically_permitted"
    RESTRICTED = "restricted"
    HUMAN_APPROVED = "human_approved"
    PROHIBITED = "prohibited"


class ToolHandler(Protocol):
    """Implementation contract for one trusted, versioned core Tool."""

    def validate_input(self, input_document: object) -> None:
        """Raise when the input does not satisfy this Tool version's contract."""

    def execute(self, input_document: object) -> object:
        """Execute the Tool and return its result."""


@dataclass(frozen=True, slots=True)
class ToolDescriptor:
    """Immutable, declarative metadata; permission declarations are not grants."""

    tool_id: str
    version: int
    description: str
    required_permissions: tuple[str, ...]
    operation_class: ToolOperationClass


@dataclass(frozen=True, slots=True)
class _ToolRegistration:
    descriptor: ToolDescriptor
    handler: ToolHandler


_TOOL_ID_PATTERN = re.compile(r"^core\\.[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_PERMISSION_ID_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")


class ToolRegistry:
    """In-memory catalog of explicitly declared, trusted core Tool versions.

    Public lookup returns metadata only. This registry does not grant permissions,
    approve operations, load plugins, or expose an invocation method. A future
    permission-enforcing gateway must mediate every Tool invocation.
    """

    def __init__(self) -> None:
        self._registrations: dict[tuple[str, int], _ToolRegistration] = {}

    def register(self, descriptor: ToolDescriptor, handler: ToolHandler) -> None:
        """Register one core Tool version; replacement requires a new Registry."""
        self._validate_descriptor(descriptor)
        if not callable(getattr(handler, "validate_input", None)) or not callable(
            getattr(handler, "execute", None)
        ):
            raise ToolRegistrationError("handler must implement validate_input and execute")

        key = (descriptor.tool_id, descriptor.version)
        if key in self._registrations:
            raise DuplicateToolError("a Tool is already registered for this ID/version")
        self._registrations[key] = _ToolRegistration(descriptor, handler)

    def resolve(self, tool_id: str, version: int) -> ToolDescriptor:
        """Return exact-version metadata or fail closed; never returns executable code."""
        self._validate_lookup(tool_id, version)
        try:
            return self._registrations[(tool_id, version)].descriptor
        except KeyError as error:
            raise ToolNotRegisteredError(
                "no Tool is registered for the exact ID and version"
            ) from error

    def list_tools(self) -> tuple[ToolDescriptor, ...]:
        """Return an immutable, deterministically ordered metadata snapshot."""
        return tuple(
            registration.descriptor
            for _, registration in sorted(self._registrations.items())
        )

    @staticmethod
    def _validate_descriptor(descriptor: ToolDescriptor) -> None:
        if not isinstance(descriptor, ToolDescriptor):
            raise ToolRegistrationError("descriptor must be a ToolDescriptor")
        if (
            not isinstance(descriptor.tool_id, str)
            or _TOOL_ID_PATTERN.fullmatch(descriptor.tool_id) is None
        ):
            raise ToolRegistrationError("tool_id must use the core.<name> namespace")
        if (
            not isinstance(descriptor.version, int)
            or isinstance(descriptor.version, bool)
            or descriptor.version < 1
        ):
            raise ToolRegistrationError("version must be a positive integer")
        if (
            not isinstance(descriptor.description, str)
            or not descriptor.description.strip()
            or len(descriptor.description) > 500
            or any(ord(character) < 32 for character in descriptor.description)
        ):
            raise ToolRegistrationError("description must contain 1 to 500 printable chars")
        if (
            not isinstance(descriptor.required_permissions, tuple)
            or not descriptor.required_permissions
        ):
            raise ToolRegistrationError("every Tool must declare required permissions")
        if any(
            not isinstance(permission, str)
            or _PERMISSION_ID_PATTERN.fullmatch(permission) is None
            for permission in descriptor.required_permissions
        ):
            raise ToolRegistrationError("required permissions must be valid identifiers")
        if len(set(descriptor.required_permissions)) != len(
            descriptor.required_permissions
        ):
            raise ToolRegistrationError("required permissions must be unique")
        if not isinstance(descriptor.operation_class, ToolOperationClass):
            raise ToolRegistrationError("operation_class must be a ToolOperationClass")
        if descriptor.operation_class is ToolOperationClass.PROHIBITED:
            raise ToolRegistrationError("prohibited operations cannot be registered as Tools")

    @staticmethod
    def _validate_lookup(tool_id: str, version: int) -> None:
        if (
            not isinstance(tool_id, str)
            or _TOOL_ID_PATTERN.fullmatch(tool_id) is None
        ):
            raise ToolRegistrationError("tool_id must use the core.<name> namespace")
        if (
            not isinstance(version, int)
            or isinstance(version, bool)
            or version < 1
        ):
            raise ToolRegistrationError("version must be a positive integer")
