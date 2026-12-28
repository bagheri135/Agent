"""Append-only, hash-chained, redacted audit log for security-relevant events.

This module records security decisions and outcomes in memory as an append-only
chain of immutable events. Every recorded text field and detail value passes
through secret redaction before it is stored, and every event is linked to its
predecessor by a SHA-256 hash so tampering, reordering or removal is detectable.

It does not persist events to durable storage, ship them to a collector, expose
an API, or enforce permissions, approvals or isolation; those remain separate
security boundaries.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from agent.secrets import REDACTED, is_secret_key_name, redact


class AuditError(ValueError):
    """Raised when an audit event or audit log operation is invalid."""


class AuditLogFullError(AuditError):
    """Raised when the audit log reached its configured capacity."""


class AuditEventType(StrEnum):
    """Stable categories of security-relevant audit events."""

    PERMISSION_GRANT = "permission.grant"
    PERMISSION_DENIAL = "permission.denial"
    APPROVAL_REQUEST = "approval.request"
    APPROVAL_DECISION = "approval.decision"
    APPROVAL_REVOCATION = "approval.revocation"
    APPROVAL_OUTCOME = "approval.outcome"
    TOOL_INVOCATION = "tool.invocation"
    SECRET_ACCESS = "secret.access"
    FILESYSTEM_ACCESS = "filesystem.access"
    NETWORK_ACCESS = "network.access"
    SANDBOX_EXECUTION = "sandbox.execution"
    SECURITY_VIOLATION = "security.violation"


class AuditOutcome(StrEnum):
    """Outcome recorded for one audited action."""

    ALLOWED = "allowed"
    DENIED = "denied"
    FAILED = "failed"


GENESIS_HASH = "0" * 64
MAX_DETAILS = 32
MAX_DETAIL_VALUE_LENGTH = 1000

_ACTOR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}$")
_DETAIL_KEY = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
_HASH = re.compile(r"^[0-9a-f]{64}$")


def _text(value: object, field: str, limit: int = 500) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or len(value) > limit
        or any(ord(character) < 32 for character in value)
    ):
        raise AuditError(f"{field} must contain 1 to {limit} printable characters")
    return value


def _optional_text(value: object, field: str, limit: int = 500) -> str | None:
    if value is None:
        return None
    return _text(value, field, limit)


def _actor(value: object, field: str) -> str:
    if not isinstance(value, str) or not _ACTOR.fullmatch(value):
        raise AuditError(f"{field} must be a valid identifier")
    return value


def _timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise AuditError(f"{field} must be a timezone-aware datetime")
    return value


def _redacted_text(value: object, field: str, limit: int = 500) -> str:
    if not isinstance(value, str):
        raise AuditError(f"{field} must be a string")
    redacted = redact(value)
    if not isinstance(redacted, str):
        raise AuditError(f"{field} could not be redacted")
    return _text(redacted, field, limit)


def _redacted_optional_text(value: object, field: str, limit: int = 500) -> str | None:
    if value is None:
        return None
    return _redacted_text(value, field, limit)


def _normalize_details(details: object) -> tuple[tuple[str, str | int | float | bool | None], ...]:
    if details is None:
        return ()
    if not isinstance(details, Mapping):
        raise AuditError("details must be a mapping")
    if len(details) > MAX_DETAILS:
        raise AuditError(f"details may contain at most {MAX_DETAILS} entries")
    normalized: dict[str, str | int | float | bool | None] = {}
    for key, value in details.items():
        if not isinstance(key, str) or not _DETAIL_KEY.fullmatch(key):
            raise AuditError("detail keys must be lowercase identifiers")
        redacted_key = redact(key)
        if not isinstance(redacted_key, str) or not _DETAIL_KEY.fullmatch(redacted_key):
            raise AuditError("detail key is invalid after redaction")
        if redacted_key in normalized:
            raise AuditError("detail keys must be unique after redaction")
        if is_secret_key_name(key) and value is not None and value != "" and value != REDACTED:
            normalized[redacted_key] = REDACTED
            continue
        if value is None or isinstance(value, bool):
            normalized[redacted_key] = value
        elif isinstance(value, int):
            normalized[redacted_key] = value
        elif isinstance(value, float):
            if not math.isfinite(value):
                raise AuditError("detail values must be finite")
            normalized[redacted_key] = value
        elif isinstance(value, str):
            redacted_value = redact(value)
            if not isinstance(redacted_value, str):
                raise AuditError("detail value could not be redacted")
            if len(redacted_value) > MAX_DETAIL_VALUE_LENGTH:
                raise AuditError(
                    f"detail values may contain at most {MAX_DETAIL_VALUE_LENGTH} characters"
                )
            if any(ord(character) < 32 for character in redacted_value):
                raise AuditError("detail values must be printable")
            normalized[redacted_key] = redacted_value
        else:
            raise AuditError("detail values must be strings, numbers, booleans or null")
    return tuple(sorted(normalized.items()))


def _canonical_payload(
    *,
    sequence: int,
    event_id: str,
    event_type: AuditEventType,
    occurred_at: datetime,
    actor_id: str,
    agent_id: str | None,
    action: str,
    resource: str | None,
    outcome: AuditOutcome,
    reason: str,
    details: tuple[tuple[str, str | int | float | bool | None], ...],
    previous_hash: str,
) -> str:
    return json.dumps(
        {
            "sequence": sequence,
            "event_id": event_id,
            "event_type": event_type.value,
            "occurred_at": occurred_at.isoformat(),
            "actor_id": actor_id,
            "agent_id": agent_id,
            "action": action,
            "resource": resource,
            "outcome": outcome.value,
            "reason": reason,
            "details": [[key, value] for key, value in details],
            "previous_hash": previous_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _entry_hash(
    *,
    sequence: int,
    event_id: str,
    event_type: AuditEventType,
    occurred_at: datetime,
    actor_id: str,
    agent_id: str | None,
    action: str,
    resource: str | None,
    outcome: AuditOutcome,
    reason: str,
    details: tuple[tuple[str, str | int | float | bool | None], ...],
    previous_hash: str,
) -> str:
    payload = _canonical_payload(
        sequence=sequence,
        event_id=event_id,
        event_type=event_type,
        occurred_at=occurred_at,
        actor_id=actor_id,
        agent_id=agent_id,
        action=action,
        resource=resource,
        outcome=outcome,
        reason=reason,
        details=details,
        previous_hash=previous_hash,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """One immutable, redacted, hash-chained audit record."""

    sequence: int
    event_id: str
    event_type: AuditEventType
    occurred_at: datetime
    actor_id: str
    action: str
    outcome: AuditOutcome
    reason: str
    agent_id: str | None
    resource: str | None
    details: tuple[tuple[str, str | int | float | bool | None], ...]
    previous_hash: str
    entry_hash: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.sequence, int)
            or isinstance(self.sequence, bool)
            or self.sequence < 1
        ):
            raise AuditError("sequence must be a positive integer")
        if not isinstance(self.event_id, str) or self.event_id != f"evt-{self.sequence:08d}":
            raise AuditError("event_id must match the event sequence")
        if not isinstance(self.event_type, AuditEventType):
            raise AuditError("event_type must be an AuditEventType")
        _timestamp(self.occurred_at, "occurred_at")
        _actor(self.actor_id, "actor_id")
        _text(self.action, "action")
        if not isinstance(self.outcome, AuditOutcome):
            raise AuditError("outcome must be an AuditOutcome")
        _text(self.reason, "reason")
        if self.agent_id is not None:
            _actor(self.agent_id, "agent_id")
        _optional_text(self.resource, "resource")
        if not isinstance(self.details, tuple):
            raise AuditError("details must be a tuple of key/value pairs")
        if len(self.details) > MAX_DETAILS:
            raise AuditError(f"details may contain at most {MAX_DETAILS} entries")
        seen_keys: list[str] = []
        for pair in self.details:
            if (
                not isinstance(pair, tuple)
                or len(pair) != 2
                or not isinstance(pair[0], str)
                or not _DETAIL_KEY.fullmatch(pair[0])
            ):
                raise AuditError("details contain an invalid entry")
            key, value = pair
            if seen_keys and key <= seen_keys[-1]:
                raise AuditError("detail keys must be unique and sorted")
            seen_keys.append(key)
            if value is None or isinstance(value, bool) or isinstance(value, int):
                continue
            if isinstance(value, float):
                if not math.isfinite(value):
                    raise AuditError("detail values must be finite")
            elif isinstance(value, str):
                if len(value) > MAX_DETAIL_VALUE_LENGTH:
                    raise AuditError(
                        f"detail values may contain at most {MAX_DETAIL_VALUE_LENGTH} characters"
                    )
                if any(ord(character) < 32 for character in value):
                    raise AuditError("detail values must be printable")
            else:
                raise AuditError("detail values must be strings, numbers, booleans or null")
        if not isinstance(self.previous_hash, str) or not _HASH.fullmatch(self.previous_hash):
            raise AuditError("previous_hash must be a lowercase SHA-256 hex digest")
        if not isinstance(self.entry_hash, str) or not _HASH.fullmatch(self.entry_hash):
            raise AuditError("entry_hash must be a lowercase SHA-256 hex digest")
        expected = _entry_hash(
            sequence=self.sequence,
            event_id=self.event_id,
            event_type=self.event_type,
            occurred_at=self.occurred_at,
            actor_id=self.actor_id,
            agent_id=self.agent_id,
            action=self.action,
            resource=self.resource,
            outcome=self.outcome,
            reason=self.reason,
            details=self.details,
            previous_hash=self.previous_hash,
        )
        if expected != self.entry_hash:
            raise AuditError("entry_hash does not match the event content")

    def detail(self, key: str) -> str | int | float | bool | None:
        """Return one detail value, or ``None`` when the key is absent."""
        for name, value in self.details:
            if name == key:
                return value
        return None

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation of this event."""
        return {
            "sequence": self.sequence,
            "event_id": self.event_id,
            "event_type": self.event_type.value,
            "occurred_at": self.occurred_at.isoformat(),
            "actor_id": self.actor_id,
            "agent_id": self.agent_id,
            "action": self.action,
            "resource": self.resource,
            "outcome": self.outcome.value,
            "reason": self.reason,
            "details": {key: value for key, value in self.details},
            "previous_hash": self.previous_hash,
            "entry_hash": self.entry_hash,
        }


@dataclass(frozen=True, slots=True)
class AuditVerification:
    """Result of verifying an audit chain."""

    valid: bool
    event_count: int
    first_invalid_sequence: int | None = None
    reason: str = "ok"

    def __post_init__(self) -> None:
        if not isinstance(self.valid, bool):
            raise AuditError("valid must be a boolean")
        if not isinstance(self.event_count, int) or isinstance(self.event_count, bool):
            raise AuditError("event_count must be an integer")
        if self.event_count < 0:
            raise AuditError("event_count cannot be negative")
        if not isinstance(self.reason, str) or not self.reason:
            raise AuditError("reason must be a non-empty string")
        if self.valid and (self.first_invalid_sequence is not None or self.reason != "ok"):
            raise AuditError("valid verification results cannot name an invalid sequence")
        if not self.valid and self.first_invalid_sequence is None:
            raise AuditError("invalid verification results must name the first invalid sequence")


def verify_events(events: Iterable[AuditEvent]) -> AuditVerification:
    """Verify sequence continuity, hash links and entry hashes of an event chain."""
    try:
        ordered = tuple(events)
    except TypeError:
        return AuditVerification(False, 0, 1, "invalid_chain")
    previous_hash = GENESIS_HASH
    for index, event in enumerate(ordered, start=1):
        if not isinstance(event, AuditEvent):
            return AuditVerification(False, len(ordered), index, "invalid_event")
        if event.sequence != index:
            return AuditVerification(False, len(ordered), index, "sequence_mismatch")
        if event.previous_hash != previous_hash:
            return AuditVerification(False, len(ordered), index, "previous_hash_mismatch")
        expected = _entry_hash(
            sequence=event.sequence,
            event_id=event.event_id,
            event_type=event.event_type,
            occurred_at=event.occurred_at,
            actor_id=event.actor_id,
            agent_id=event.agent_id,
            action=event.action,
            resource=event.resource,
            outcome=event.outcome,
            reason=event.reason,
            details=event.details,
            previous_hash=event.previous_hash,
        )
        if expected != event.entry_hash:
            return AuditVerification(False, len(ordered), index, "entry_hash_mismatch")
        previous_hash = event.entry_hash
    return AuditVerification(True, len(ordered))


_ALLOWED_EXPORT_KEYS = frozenset(
    {
        "sequence",
        "event_id",
        "event_type",
        "occurred_at",
        "actor_id",
        "action",
        "outcome",
        "reason",
        "agent_id",
        "resource",
        "details",
        "previous_hash",
        "entry_hash",
    }
)


def load_jsonl(text: str) -> tuple[AuditEvent, ...]:
    """Parse exported JSON Lines back into a verified event chain.

    Malformed lines, unknown fields, non-redacted content and broken hash chains
    raise ``AuditError`` rather than returning a partial chain.
    """
    if not isinstance(text, str):
        raise AuditError("audit export must be a string")
    events: list[AuditEvent] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            document = json.loads(line)
        except ValueError as error:
            raise AuditError("audit export contains invalid JSON") from error
        if not isinstance(document, dict):
            raise AuditError("audit export lines must be JSON objects")
        if set(document) - _ALLOWED_EXPORT_KEYS:
            raise AuditError("audit export contains unknown fields")
        try:
            event_type = AuditEventType(document["event_type"])
            outcome = AuditOutcome(document["outcome"])
            occurred_at = datetime.fromisoformat(document["occurred_at"])
            details_document = document.get("details", {})
            if not isinstance(details_document, dict):
                raise AuditError("details must be a JSON object")
            for key, value in details_document.items():
                if not isinstance(key, str) or not _DETAIL_KEY.fullmatch(key):
                    raise AuditError("detail keys must be lowercase identifiers")
                if redact(key) != key:
                    raise AuditError("audit export contains unredacted sensitive content")
                if (
                    is_secret_key_name(key)
                    and value is not None
                    and value != ""
                    and value != REDACTED
                ):
                    raise AuditError("audit export contains unredacted sensitive content")
                if isinstance(value, str) and redact(value) != value:
                    raise AuditError("audit export contains unredacted sensitive content")
            for field_name in ("actor_id", "agent_id", "action", "reason", "resource"):
                field_value = document.get(field_name)
                if isinstance(field_value, str) and redact(field_value) != field_value:
                    raise AuditError("audit export contains unredacted sensitive content")
            details = _normalize_details(details_document)
            event = AuditEvent(
                sequence=document["sequence"],
                event_id=document["event_id"],
                event_type=event_type,
                occurred_at=occurred_at,
                actor_id=document["actor_id"],
                action=document["action"],
                outcome=outcome,
                reason=document["reason"],
                agent_id=document.get("agent_id"),
                resource=document.get("resource"),
                details=details,
                previous_hash=document["previous_hash"],
                entry_hash=document["entry_hash"],
            )
        except AuditError:
            raise
        except (KeyError, TypeError, ValueError) as error:
            raise AuditError("audit export contains an invalid event") from error
        events.append(event)
    verification = verify_events(events)
    if not verification.valid:
        raise AuditError(f"audit export chain is invalid: {verification.reason}")
    return tuple(events)


class AuditLog:
    """Thread-safe, append-only, hash-chained audit log with bounded capacity.

    Capacity is a hard limit: when the log is full, ``append`` raises
    ``AuditLogFullError`` instead of silently dropping or overwriting records.
    """

    def __init__(self, *, max_events: int = 10000) -> None:
        if not isinstance(max_events, int) or isinstance(max_events, bool) or max_events < 1:
            raise AuditError("max_events must be a positive integer")
        self._max_events = max_events
        self._lock = threading.Lock()
        self._events: list[AuditEvent] = []

    @property
    def max_events(self) -> int:
        """Return the configured maximum number of retained events."""
        return self._max_events

    @property
    def head_hash(self) -> str:
        """Return the hash of the newest event, or the genesis hash when empty."""
        with self._lock:
            return self._events[-1].entry_hash if self._events else GENESIS_HASH

    def __len__(self) -> int:
        with self._lock:
            return len(self._events)

    def append(
        self,
        *,
        event_type: AuditEventType,
        occurred_at: datetime,
        actor_id: str,
        action: str,
        outcome: AuditOutcome,
        reason: str,
        agent_id: str | None = None,
        resource: str | None = None,
        details: Mapping[str, object] | None = None,
    ) -> AuditEvent:
        """Redact, validate and append one event to the chain."""
        if not isinstance(event_type, AuditEventType):
            raise AuditError("event_type must be an AuditEventType")
        if not isinstance(outcome, AuditOutcome):
            raise AuditError("outcome must be an AuditOutcome")
        _timestamp(occurred_at, "occurred_at")
        redacted_actor = _actor(
            redact(actor_id) if isinstance(actor_id, str) else actor_id, "actor_id"
        )
        redacted_agent = (
            _actor(redact(agent_id), "agent_id") if isinstance(agent_id, str) else agent_id
        )
        redacted_action = _redacted_text(action, "action")
        redacted_reason = _redacted_text(reason, "reason")
        redacted_resource = _redacted_optional_text(resource, "resource")
        normalized_details = _normalize_details(details)
        with self._lock:
            if len(self._events) >= self._max_events:
                raise AuditLogFullError("audit log capacity is exhausted")
            sequence = len(self._events) + 1
            event_id = f"evt-{sequence:08d}"
            previous_hash = self._events[-1].entry_hash if self._events else GENESIS_HASH
            entry_hash = _entry_hash(
                sequence=sequence,
                event_id=event_id,
                event_type=event_type,
                occurred_at=occurred_at,
                actor_id=redacted_actor,
                agent_id=redacted_agent,
                action=redacted_action,
                resource=redacted_resource,
                outcome=outcome,
                reason=redacted_reason,
                details=normalized_details,
                previous_hash=previous_hash,
            )
            event = AuditEvent(
                sequence=sequence,
                event_id=event_id,
                event_type=event_type,
                occurred_at=occurred_at,
                actor_id=redacted_actor,
                action=redacted_action,
                outcome=outcome,
                reason=redacted_reason,
                agent_id=redacted_agent,
                resource=redacted_resource,
                details=normalized_details,
                previous_hash=previous_hash,
                entry_hash=entry_hash,
            )
            self._events.append(event)
            return event

    def events(self) -> tuple[AuditEvent, ...]:
        """Return an immutable snapshot of the recorded chain."""
        with self._lock:
            return tuple(self._events)

    def verify(self) -> AuditVerification:
        """Verify the recorded chain."""
        with self._lock:
            snapshot = tuple(self._events)
        return verify_events(snapshot)

    def to_jsonl(self) -> str:
        """Export the chain as JSON Lines for durable storage or transfer."""
        with self._lock:
            snapshot = tuple(self._events)
        return "".join(
            json.dumps(event.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            + "\n"
            for event in snapshot
        )
