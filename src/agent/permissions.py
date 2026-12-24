"""Fail-closed, in-memory permission definitions and authorization evaluation.

This module evaluates authorization metadata only. It does not persist grants, request
human approval, audit decisions, or execute Tools.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from collections.abc import Iterable, Mapping
from datetime import datetime
from enum import StrEnum

from agent.tool_registry import ToolDescriptor


class PermissionModelError(ValueError):
    """Raised when a permission model value is malformed."""


class GrantSource(StrEnum):
    """Explicit principal that issued an Agent-bound grant."""

    OWNER = "owner"
    USER = "user"


class DenialReason(StrEnum):
    """Stable machine-readable reasons for a denied authorization decision."""

    INVALID_REQUEST = "invalid_request"
    UNKNOWN_PERMISSION = "unknown_permission"
    POLICY_DENIED = "policy_denied"
    DECLARATION_MISSING = "declaration_missing"
    GRANT_MISSING = "grant_missing"
    GRANT_EXPIRED = "grant_expired"
    GRANT_NOT_ACTIVE = "grant_not_active"


_PERMISSION_ID = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_SCOPE_KIND = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_SCOPE_VALUE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,254}$")


def _non_empty_identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise PermissionModelError(f"{field} must be a non-empty, trimmed string")
    return value


@dataclass(frozen=True, slots=True)
class PermissionDefinition:
    """A named permission definition; defining a permission grants nothing."""

    permission_id: str
    description: str

    def __post_init__(self) -> None:
        if not isinstance(self.permission_id, str) or not _PERMISSION_ID.fullmatch(
            self.permission_id
        ):
            raise PermissionModelError("permission_id must be a valid permission identifier")
        if (
            not isinstance(self.description, str)
            or not self.description.strip()
            or len(self.description) > 500
        ):
            raise PermissionModelError("description must contain 1 to 500 characters")


@dataclass(frozen=True, slots=True)
class PermissionScope:
    """An exact resource scope. Wildcards, patterns, and implicit inheritance are forbidden."""

    kind: str
    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str) or not _SCOPE_KIND.fullmatch(self.kind):
            raise PermissionModelError("scope kind must be a valid identifier")
        if (
            not isinstance(self.value, str)
            or not _SCOPE_VALUE.fullmatch(self.value)
            or "*" in self.value
            or "?" in self.value
        ):
            raise PermissionModelError("scope value must be an exact, non-wildcard identifier")


@dataclass(frozen=True, slots=True)
class PermissionRequirement:
    """One exact permission and scope required for an operation."""

    permission_id: str
    scope: PermissionScope

    def __post_init__(self) -> None:
        if not isinstance(self.permission_id, str) or not _PERMISSION_ID.fullmatch(
            self.permission_id
        ):
            raise PermissionModelError("permission_id must be a valid permission identifier")
        if not isinstance(self.scope, PermissionScope):
            raise PermissionModelError("scope must be a PermissionScope")


@dataclass(frozen=True, slots=True)
class PermissionDeclaration:
    """A Plugin/Tool declaration. It is a request, never a grant."""

    principal_id: str
    requirements: tuple[PermissionRequirement, ...]

    def __post_init__(self) -> None:
        _non_empty_identifier(self.principal_id, "principal_id")
        if not isinstance(self.requirements, tuple) or not self.requirements:
            raise PermissionModelError("declaration requirements must be a non-empty tuple")
        if any(not isinstance(item, PermissionRequirement) for item in self.requirements):
            raise PermissionModelError("declaration contains an invalid requirement")
        if len(set(self.requirements)) != len(self.requirements):
            raise PermissionModelError("declaration requirements must be unique")


@dataclass(frozen=True, slots=True)
class PermissionGrant:
    """An explicit Agent-owned grant issued by a distinct authorized principal."""

    grant_id: str
    agent_id: str
    permission_id: str
    scope: PermissionScope
    source: GrantSource
    grantor_id: str
    reason: str
    created_at: datetime
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        _non_empty_identifier(self.grant_id, "grant_id")
        _non_empty_identifier(self.agent_id, "agent_id")
        _non_empty_identifier(self.grantor_id, "grantor_id")
        if self.agent_id == self.grantor_id:
            raise PermissionModelError("an Agent cannot grant permission to itself")
        if not isinstance(self.permission_id, str) or not _PERMISSION_ID.fullmatch(
            self.permission_id
        ):
            raise PermissionModelError("permission_id must be a valid permission identifier")
        if not isinstance(self.scope, PermissionScope):
            raise PermissionModelError("scope must be a PermissionScope")
        if not isinstance(self.source, GrantSource):
            raise PermissionModelError("source must be an explicit GrantSource")
        if not isinstance(self.reason, str) or not self.reason.strip() or len(self.reason) > 500:
            raise PermissionModelError("grant reason must contain 1 to 500 characters")
        _validate_timestamp(self.created_at, "created_at")
        if self.expires_at is not None:
            _validate_timestamp(self.expires_at, "expires_at")
            if self.expires_at <= self.created_at:
                raise PermissionModelError("expires_at must be later than created_at")


@dataclass(frozen=True, slots=True)
class PermissionPolicy:
    """Explicit allow-list policy. Empty or missing policy state is not permissive."""

    definitions: tuple[PermissionDefinition, ...]
    allowed_requirements: tuple[PermissionRequirement, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.definitions, tuple) or not isinstance(
            self.allowed_requirements, tuple
        ):
            raise PermissionModelError("policy collections must be tuples")
        if any(not isinstance(item, PermissionDefinition) for item in self.definitions):
            raise PermissionModelError("policy contains an invalid permission definition")
        if any(not isinstance(item, PermissionRequirement) for item in self.allowed_requirements):
            raise PermissionModelError("policy contains an invalid requirement")
        ids = [item.permission_id for item in self.definitions]
        if len(set(ids)) != len(ids):
            raise PermissionModelError("permission definitions must have unique identifiers")
        if len(set(self.allowed_requirements)) != len(self.allowed_requirements):
            raise PermissionModelError("policy requirements must be unique")
        known = set(ids)
        if any(item.permission_id not in known for item in self.allowed_requirements):
            raise PermissionModelError("policy cannot allow an undefined permission")


@dataclass(frozen=True, slots=True)
class AuthorizationDecision:
    """Immutable allow/deny result with a stable reason and optional requirement."""

    allowed: bool
    reason: str
    requirement: PermissionRequirement | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.allowed, bool) or not isinstance(self.reason, str):
            raise PermissionModelError("authorization decision is invalid")
        if self.allowed and self.reason != "allowed":
            raise PermissionModelError("allowed decisions must use the allowed reason")
        if not self.allowed and self.reason == "allowed":
            raise PermissionModelError("denied decisions cannot use the allowed reason")


def _validate_timestamp(value: object, field: str) -> None:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise PermissionModelError(f"{field} must be a timezone-aware datetime")


def evaluate_permissions(
    *,
    agent_id: str,
    requirements: Iterable[PermissionRequirement],
    grants: Iterable[PermissionGrant],
    policy: PermissionPolicy,
    now: datetime,
    declaration: PermissionDeclaration | None = None,
) -> AuthorizationDecision:
    """Evaluate every exact requirement without side effects; malformed state denies."""
    try:
        _non_empty_identifier(agent_id, "agent_id")
        _validate_timestamp(now, "now")
        required = tuple(requirements)
        available_grants = tuple(grants)
        if not required or any(not isinstance(item, PermissionRequirement) for item in required):
            raise PermissionModelError("requirements must be a non-empty collection")
        if any(not isinstance(item, PermissionGrant) for item in available_grants):
            raise PermissionModelError("grants contain an invalid value")
        if not isinstance(policy, PermissionPolicy):
            raise PermissionModelError("policy is missing or invalid")
        if declaration is not None and not isinstance(declaration, PermissionDeclaration):
            raise PermissionModelError("declaration is invalid")
        if len(set(required)) != len(required):
            raise PermissionModelError("requirements must be unique")
    except (TypeError, ValueError, PermissionModelError):
        return AuthorizationDecision(False, DenialReason.INVALID_REQUEST.value)

    known = {item.permission_id for item in policy.definitions}
    for requirement in required:
        if requirement.permission_id not in known:
            return AuthorizationDecision(
                False, DenialReason.UNKNOWN_PERMISSION.value, requirement
            )
        if requirement not in policy.allowed_requirements:
            return AuthorizationDecision(False, DenialReason.POLICY_DENIED.value, requirement)
        if declaration is not None and requirement not in declaration.requirements:
            return AuthorizationDecision(
                False, DenialReason.DECLARATION_MISSING.value, requirement
            )

        matching = [
            grant
            for grant in available_grants
            if grant.agent_id == agent_id
            and grant.permission_id == requirement.permission_id
            and grant.scope == requirement.scope
        ]
        if not matching:
            return AuthorizationDecision(False, DenialReason.GRANT_MISSING.value, requirement)
        if not any(grant.created_at <= now for grant in matching):
            return AuthorizationDecision(
                False, DenialReason.GRANT_NOT_ACTIVE.value, requirement
            )
        if not any(
            grant.created_at <= now and (grant.expires_at is None or now < grant.expires_at)
            for grant in matching
        ):
            return AuthorizationDecision(
                False, DenialReason.GRANT_EXPIRED.value, requirement
            )

    return AuthorizationDecision(True, "allowed")


def evaluate_tool_access(
    *,
    descriptor: ToolDescriptor,
    scope_by_permission: Mapping[str, PermissionScope],
    agent_id: str,
    grants: Iterable[PermissionGrant],
    policy: PermissionPolicy,
    now: datetime,
) -> AuthorizationDecision:
    """Evaluate a Tool's declarations as requirements; never accesses its Handler."""
    try:
        if not isinstance(descriptor, ToolDescriptor):
            raise PermissionModelError("descriptor is invalid")
        if not isinstance(scope_by_permission, Mapping):
            raise PermissionModelError("scope mapping is invalid")
        if set(scope_by_permission) != set(descriptor.required_permissions):
            raise PermissionModelError("every declared permission needs one exact scope")
        requirements = tuple(
            PermissionRequirement(permission_id, scope_by_permission[permission_id])
            for permission_id in descriptor.required_permissions
        )
        declaration = PermissionDeclaration(descriptor.tool_id, requirements)
    except (AttributeError, KeyError, TypeError, ValueError, PermissionModelError):
        return AuthorizationDecision(False, DenialReason.INVALID_REQUEST.value)

    return evaluate_permissions(
        agent_id=agent_id,
        requirements=requirements,
        grants=grants,
        policy=policy,
        now=now,
        declaration=declaration,
    )
