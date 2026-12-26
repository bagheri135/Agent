"""Fail-closed human approval workflow for sensitive and high-risk operations.

This module is an in-memory approval gate. It records approval requests, records
decisions made by a distinct human principal, and authorizes an exact operation
only while a matching, unexpired, single-use approval exists. It does not persist
approvals, deliver notifications, render a UI, write audit logs, evaluate
permissions, or execute Tools; those remain separate security boundaries.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from agent.permissions import PermissionRequirement
from agent.tool_registry import ToolOperationClass


class ApprovalError(ValueError):
    """Raised when an approval value or transition is invalid."""


class ApprovalNotFoundError(ApprovalError, LookupError):
    """Raised when an approval request identifier is unknown."""


class ApprovalStateError(ApprovalError):
    """Raised when a transition is not allowed from the current approval state."""


class ApprovalStatus(StrEnum):
    """Lifecycle state of one approval request."""

    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"
    CONSUMED = "consumed"
    REVOKED = "revoked"


class ApprovalReason(StrEnum):
    """Stable machine-readable reasons for an approval authorization outcome."""

    APPROVED = "approved"
    NOT_REQUIRED = "not_required"
    PROHIBITED = "prohibited"
    APPROVAL_MISSING = "approval_missing"
    APPROVAL_PENDING = "approval_pending"
    APPROVAL_DENIED = "approval_denied"
    APPROVAL_EXPIRED = "approval_expired"
    APPROVAL_REVOKED = "approval_revoked"
    APPROVAL_CONSUMED = "approval_consumed"
    INVALID_REQUEST = "invalid_request"


_APPROVAL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_TOOL_ID = re.compile(r"^core\.[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_APPROVABLE_CLASSES = (ToolOperationClass.RESTRICTED, ToolOperationClass.HUMAN_APPROVED)


def _non_empty_text(value: object, field: str, limit: int) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or len(value) > limit
        or any(ord(character) < 32 for character in value)
    ):
        raise ApprovalError(f"{field} must contain 1 to {limit} printable characters")
    return value


def _identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not _APPROVAL_ID.fullmatch(value):
        raise ApprovalError(f"{field} must be a valid identifier")
    return value


def _timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ApprovalError(f"{field} must be a timezone-aware datetime")
    return value


def compute_action_digest(input_document: object) -> str:
    """Return a stable SHA-256 digest of a canonical JSON representation.

    The digest binds an approval to the exact action input. Inputs that cannot be
    represented as canonical JSON are rejected rather than approximated.
    """
    try:
        canonical = json.dumps(
            input_document,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as error:
        raise ApprovalError("action input cannot be represented as canonical JSON") from error
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ApprovalRequest:
    """One request for human approval of an exact, high-risk operation."""

    approval_id: str
    agent_id: str
    tool_id: str
    tool_version: int
    operation_class: ToolOperationClass
    requirements: tuple[PermissionRequirement, ...]
    action_digest: str
    summary: str
    requested_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        _identifier(self.approval_id, "approval_id")
        _non_empty_text(self.agent_id, "agent_id", 128)
        if not isinstance(self.tool_id, str) or not _TOOL_ID.fullmatch(self.tool_id):
            raise ApprovalError("tool_id must use the core.<name> namespace")
        if (
            not isinstance(self.tool_version, int)
            or isinstance(self.tool_version, bool)
            or self.tool_version < 1
        ):
            raise ApprovalError("tool_version must be a positive integer")
        if not isinstance(self.operation_class, ToolOperationClass):
            raise ApprovalError("operation_class must be a ToolOperationClass")
        if self.operation_class not in _APPROVABLE_CLASSES:
            raise ApprovalError("only restricted or human-approved operations may be requested")
        if not isinstance(self.requirements, tuple) or not self.requirements:
            raise ApprovalError("requirements must be a non-empty tuple")
        if any(not isinstance(item, PermissionRequirement) for item in self.requirements):
            raise ApprovalError("requirements contain an invalid value")
        if len(set(self.requirements)) != len(self.requirements):
            raise ApprovalError("requirements must be unique")
        if not isinstance(self.action_digest, str) or not _DIGEST.fullmatch(self.action_digest):
            raise ApprovalError("action_digest must be a lowercase SHA-256 hex digest")
        _non_empty_text(self.summary, "summary", 500)
        _timestamp(self.requested_at, "requested_at")
        _timestamp(self.expires_at, "expires_at")
        if self.expires_at <= self.requested_at:
            raise ApprovalError("expires_at must be later than requested_at")


@dataclass(frozen=True, slots=True)
class ApprovalDecision:
    """A human principal's final decision on one approval request."""

    approval_id: str
    approver_id: str
    approved: bool
    decided_at: datetime
    reason: str

    def __post_init__(self) -> None:
        _identifier(self.approval_id, "approval_id")
        _non_empty_text(self.approver_id, "approver_id", 128)
        if not isinstance(self.approved, bool):
            raise ApprovalError("approved must be a boolean")
        _timestamp(self.decided_at, "decided_at")
        _non_empty_text(self.reason, "reason", 500)


@dataclass(frozen=True, slots=True)
class ApprovalPolicy:
    """Which operation classes need human approval and how long approvals live."""

    approval_required_classes: tuple[ToolOperationClass, ...] = (ToolOperationClass.HUMAN_APPROVED,)
    max_approval_lifetime_seconds: int = 3600

    def __post_init__(self) -> None:
        if not isinstance(self.approval_required_classes, tuple):
            raise ApprovalError("approval_required_classes must be a tuple")
        if any(
            not isinstance(item, ToolOperationClass) or item not in _APPROVABLE_CLASSES
            for item in self.approval_required_classes
        ):
            raise ApprovalError("only restricted or human-approved classes may require approval")
        if len(set(self.approval_required_classes)) != len(self.approval_required_classes):
            raise ApprovalError("approval_required_classes must be unique")
        if (
            not isinstance(self.max_approval_lifetime_seconds, int)
            or isinstance(self.max_approval_lifetime_seconds, bool)
            or self.max_approval_lifetime_seconds < 1
        ):
            raise ApprovalError("max_approval_lifetime_seconds must be a positive integer")


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    """Immutable snapshot of one approval request and its current state."""

    request: ApprovalRequest
    status: ApprovalStatus
    decision: ApprovalDecision | None = None
    consumed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ApprovalOutcome:
    """Fail-closed authorization result for one operation attempt."""

    allowed: bool
    reason: str
    approval_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.allowed, bool) or not isinstance(self.reason, str):
            raise ApprovalError("approval outcome is invalid")
        if self.allowed and self.reason not in (
            ApprovalReason.APPROVED.value,
            ApprovalReason.NOT_REQUIRED.value,
        ):
            raise ApprovalError("allowed outcomes must use an allowed reason")
        if not self.allowed and self.reason in (
            ApprovalReason.APPROVED.value,
            ApprovalReason.NOT_REQUIRED.value,
        ):
            raise ApprovalError("denied outcomes cannot use an allowed reason")


class ApprovalGate:
    """In-memory, single-use, fail-closed human approval gate.

    Every operation that the policy classifies as requiring human approval must
    present an approval that matches the exact Agent, Tool ID, Tool version,
    operation class, permission requirements and action digest, was granted by a
    distinct human principal, has not expired, and has not been consumed.
    """

    def __init__(self, policy: ApprovalPolicy | None = None) -> None:
        self._policy = policy if policy is not None else ApprovalPolicy()
        if not isinstance(self._policy, ApprovalPolicy):
            raise ApprovalError("policy must be an ApprovalPolicy")
        self._lock = threading.Lock()
        self._records: dict[str, ApprovalRecord] = {}

    @property
    def policy(self) -> ApprovalPolicy:
        """Return the immutable approval policy used by this gate."""
        return self._policy

    def request(self, request: ApprovalRequest) -> ApprovalRecord:
        """Record a new pending approval request; identifiers are never reused."""
        if not isinstance(request, ApprovalRequest):
            raise ApprovalError("request must be an ApprovalRequest")
        lifetime = (request.expires_at - request.requested_at).total_seconds()
        if lifetime > self._policy.max_approval_lifetime_seconds:
            raise ApprovalError("approval request exceeds the maximum approval lifetime")
        with self._lock:
            if request.approval_id in self._records:
                raise ApprovalError("an approval with this identifier already exists")
            record = ApprovalRecord(request=request, status=ApprovalStatus.PENDING)
            self._records[request.approval_id] = record
            return record

    def decide(self, decision: ApprovalDecision) -> ApprovalRecord:
        """Record a human decision on a pending, unexpired request.

        The approver must be a distinct principal from the requesting Agent.
        Decisions are final: a decided, expired, revoked or consumed request
        cannot be decided again.
        """
        if not isinstance(decision, ApprovalDecision):
            raise ApprovalError("decision must be an ApprovalDecision")
        with self._lock:
            record = self._require(decision.approval_id)
            request = record.request
            if decision.approver_id == request.agent_id:
                raise ApprovalError("an Agent cannot approve its own operation")
            if decision.decided_at < request.requested_at:
                raise ApprovalError("decision cannot precede the approval request")
            if record.status is not ApprovalStatus.PENDING:
                raise ApprovalStateError("only a pending approval request can be decided")
            if decision.decided_at >= request.expires_at:
                self._records[request.approval_id] = replace(record, status=ApprovalStatus.EXPIRED)
                raise ApprovalStateError("approval request has expired")
            status = ApprovalStatus.APPROVED if decision.approved else ApprovalStatus.DENIED
            updated = replace(record, status=status, decision=decision)
            self._records[request.approval_id] = updated
            return updated

    def revoke(
        self,
        approval_id: str,
        *,
        revoked_at: datetime,
        actor_id: str,
        reason: str,
    ) -> ApprovalRecord:
        """Revoke a pending or approved request; revocation is final."""
        _identifier(approval_id, "approval_id")
        _timestamp(revoked_at, "revoked_at")
        _non_empty_text(actor_id, "actor_id", 128)
        _non_empty_text(reason, "reason", 500)
        with self._lock:
            record = self._require(approval_id)
            if revoked_at < record.request.requested_at:
                raise ApprovalError("revocation cannot precede the approval request")
            if record.status not in (ApprovalStatus.PENDING, ApprovalStatus.APPROVED):
                raise ApprovalStateError("only a pending or approved request can be revoked")
            updated = replace(record, status=ApprovalStatus.REVOKED)
            self._records[approval_id] = updated
            return updated

    def get(self, approval_id: str) -> ApprovalRecord:
        """Return the current record for one approval identifier."""
        _identifier(approval_id, "approval_id")
        with self._lock:
            return self._require(approval_id)

    def pending(self) -> tuple[ApprovalRecord, ...]:
        """Return pending requests in deterministic identifier order."""
        with self._lock:
            return tuple(
                self._records[key]
                for key in sorted(self._records)
                if self._records[key].status is ApprovalStatus.PENDING
            )

    def authorize(
        self,
        *,
        agent_id: str,
        tool_id: str,
        tool_version: int,
        operation_class: ToolOperationClass,
        requirements: tuple[PermissionRequirement, ...],
        action_digest: str,
        now: datetime,
    ) -> ApprovalOutcome:
        """Authorize one exact operation, consuming a matching approval atomically.

        Malformed input, unknown state and every non-matching approval deny.
        A successful authorization consumes the approval so it cannot be replayed.
        """
        try:
            _non_empty_text(agent_id, "agent_id", 128)
            if not isinstance(tool_id, str) or not _TOOL_ID.fullmatch(tool_id):
                raise ApprovalError("tool_id must use the core.<name> namespace")
            if (
                not isinstance(tool_version, int)
                or isinstance(tool_version, bool)
                or tool_version < 1
            ):
                raise ApprovalError("tool_version must be a positive integer")
            if not isinstance(operation_class, ToolOperationClass):
                raise ApprovalError("operation_class must be a ToolOperationClass")
            if not isinstance(requirements, tuple) or not requirements:
                raise ApprovalError("requirements must be a non-empty tuple")
            if any(not isinstance(item, PermissionRequirement) for item in requirements):
                raise ApprovalError("requirements contain an invalid value")
            if len(set(requirements)) != len(requirements):
                raise ApprovalError("requirements must be unique")
            if not isinstance(action_digest, str) or not _DIGEST.fullmatch(action_digest):
                raise ApprovalError("action_digest must be a lowercase SHA-256 hex digest")
            _timestamp(now, "now")
        except ApprovalError:
            return ApprovalOutcome(False, ApprovalReason.INVALID_REQUEST.value)

        if operation_class is ToolOperationClass.PROHIBITED:
            return ApprovalOutcome(False, ApprovalReason.PROHIBITED.value)
        if operation_class not in self._policy.approval_required_classes:
            return ApprovalOutcome(True, ApprovalReason.NOT_REQUIRED.value)

        with self._lock:
            matches = [
                record
                for record in self._records.values()
                if record.request.agent_id == agent_id
                and record.request.tool_id == tool_id
                and record.request.tool_version == tool_version
                and record.request.operation_class is operation_class
                and record.request.requirements == requirements
                and record.request.action_digest == action_digest
            ]
            matches.sort(
                key=lambda record: (record.request.requested_at, record.request.approval_id)
            )
            if not matches:
                return ApprovalOutcome(False, ApprovalReason.APPROVAL_MISSING.value)

            for record in matches:
                if record.status is ApprovalStatus.APPROVED:
                    if now >= record.request.expires_at:
                        self._records[record.request.approval_id] = replace(
                            record, status=ApprovalStatus.EXPIRED
                        )
                        continue
                    if record.decision is not None and now < record.decision.decided_at:
                        continue
                    self._records[record.request.approval_id] = replace(
                        record, status=ApprovalStatus.CONSUMED, consumed_at=now
                    )
                    return ApprovalOutcome(
                        True, ApprovalReason.APPROVED.value, record.request.approval_id
                    )
                if record.status is ApprovalStatus.PENDING and now >= record.request.expires_at:
                    self._records[record.request.approval_id] = replace(
                        record, status=ApprovalStatus.EXPIRED
                    )

            current = [self._records[record.request.approval_id] for record in matches]
            for status, reason in (
                (ApprovalStatus.APPROVED, ApprovalReason.APPROVAL_PENDING),
                (ApprovalStatus.PENDING, ApprovalReason.APPROVAL_PENDING),
                (ApprovalStatus.DENIED, ApprovalReason.APPROVAL_DENIED),
                (ApprovalStatus.REVOKED, ApprovalReason.APPROVAL_REVOKED),
                (ApprovalStatus.EXPIRED, ApprovalReason.APPROVAL_EXPIRED),
                (ApprovalStatus.CONSUMED, ApprovalReason.APPROVAL_CONSUMED),
            ):
                if any(record.status is status for record in current):
                    return ApprovalOutcome(False, reason.value)
            return ApprovalOutcome(False, ApprovalReason.APPROVAL_MISSING.value)

    def _require(self, approval_id: str) -> ApprovalRecord:
        try:
            return self._records[approval_id]
        except KeyError as error:
            raise ApprovalNotFoundError("no approval exists for this identifier") from error
