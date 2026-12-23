
"""Database-backed, fenced Schedule concurrency leases.

A Schedule may have at most one unexpired lease. This primitive is separate from
Worker claiming and execution; a future Worker must acquire it before running a
scheduled Task and release it after completion.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from agent.db.models import Schedule, ScheduleConcurrencyLock, Task

_DEFAULT_LEASE_SECONDS = 300
_MAX_LEASE_SECONDS = 86_400


class ConcurrencyError(Exception):
    """Base class for Schedule concurrency errors."""


class ConcurrencyValidationError(ConcurrencyError, ValueError):
    """Raised when a lease request or ownership token is invalid."""


@dataclass(frozen=True, slots=True)
class ConcurrencyLease:
    """Immutable lease handle; fencing_token distinguishes successive owners."""

    schedule_id: UUID
    task_id: UUID
    lease_token: UUID
    fencing_token: int
    acquired_at: datetime
    expires_at: datetime


class ScheduleConcurrencyService:
    """Acquire, renew, and release one fenced lease per Schedule."""

    def __init__(
        self,
        session: Session,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session = session
        self._clock = clock

    def acquire(
        self,
        schedule_id: UUID | str,
        task_id: UUID | str,
        *,
        lease_seconds: int = _DEFAULT_LEASE_SECONDS,
    ) -> ConcurrencyLease | None:
        """Acquire the Schedule lease, or return None while another lease is active."""
        schedule_uuid = _uuid(schedule_id, "schedule_id")
        task_uuid = _uuid(task_id, "task_id")
        duration = _lease_seconds(lease_seconds)
        if self._session.get(Schedule, str(schedule_uuid)) is None:
            raise ConcurrencyValidationError("schedule_id does not identify an existing Schedule")
        task = self._session.scalar(
            select(Task).where(
                Task.task_id == str(task_uuid),
                Task.schedule_id == str(schedule_uuid),
                Task.source_kind == "schedule",
            )
        )
        if task is None:
            raise ConcurrencyValidationError(
                "task_id must identify a scheduled Task belonging to schedule_id"
            )

        now = _utc(self._clock())
        token = uuid4()
        expires_at = now + timedelta(seconds=duration)
        dialect = self._session.get_bind().dialect.name
        if dialect == "sqlite":
            insert_statement = sqlite_insert(ScheduleConcurrencyLock)
        elif dialect == "postgresql":
            insert_statement = pg_insert(ScheduleConcurrencyLock)
        else:
            raise ConcurrencyError(f"unsupported database dialect: {dialect}")

        statement = (
            insert_statement.values(
                schedule_id=str(schedule_uuid),
                task_id=str(task_uuid),
                lease_token=str(token),
                fencing_token=1,
                acquired_at=now,
                expires_at=expires_at,
            )
            .on_conflict_do_update(
                index_elements=[ScheduleConcurrencyLock.schedule_id],
                set_={
                    "task_id": str(task_uuid),
                    "lease_token": str(token),
                    "fencing_token": ScheduleConcurrencyLock.fencing_token + 1,
                    "acquired_at": now,
                    "expires_at": expires_at,
                },
                where=ScheduleConcurrencyLock.expires_at <= now,
            )
            .returning(ScheduleConcurrencyLock)
        )
        row = self._session.scalars(statement).one_or_none()
        return _to_lease(row) if row is not None else None

    def renew(
        self,
        lease: ConcurrencyLease,
        *,
        lease_seconds: int = _DEFAULT_LEASE_SECONDS,
    ) -> ConcurrencyLease | None:
        """Extend a live lease only for its current owner; expired leases cannot revive."""
        _validate_lease(lease)
        duration = _lease_seconds(lease_seconds)
        now = _utc(self._clock())
        statement = (
            update(ScheduleConcurrencyLock)
            .where(
                ScheduleConcurrencyLock.schedule_id == str(lease.schedule_id),
                ScheduleConcurrencyLock.task_id == str(lease.task_id),
                ScheduleConcurrencyLock.lease_token == str(lease.lease_token),
                ScheduleConcurrencyLock.fencing_token == lease.fencing_token,
                ScheduleConcurrencyLock.expires_at > now,
            )
            .values(expires_at=now + timedelta(seconds=duration))
            .returning(ScheduleConcurrencyLock)
        )
        row = self._session.scalars(statement).one_or_none()
        return _to_lease(row) if row is not None else None

    def release(self, lease: ConcurrencyLease) -> bool:
        """Expire the current owner's lease without deleting its fencing history."""
        _validate_lease(lease)
        now = _utc(self._clock())
        result = self._session.execute(
            update(ScheduleConcurrencyLock)
            .where(
                ScheduleConcurrencyLock.schedule_id == str(lease.schedule_id),
                ScheduleConcurrencyLock.task_id == str(lease.task_id),
                ScheduleConcurrencyLock.lease_token == str(lease.lease_token),
                ScheduleConcurrencyLock.fencing_token == lease.fencing_token,
                ScheduleConcurrencyLock.expires_at > now,
            )
            .values(expires_at=now)
        )
        return result.rowcount == 1


def _uuid(value: UUID | str, field: str) -> UUID:
    try:
        return value if isinstance(value, UUID) else UUID(value)
    except (TypeError, ValueError, AttributeError) as error:
        raise ConcurrencyValidationError(f"{field} must be a UUID") from error


def _lease_seconds(value: object) -> int:
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not 1 <= value <= _MAX_LEASE_SECONDS
    ):
        raise ConcurrencyValidationError(
            f"lease_seconds must be an integer from 1 to {_MAX_LEASE_SECONDS}"
        )
    return value


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ConcurrencyValidationError("lease clock must return a timezone-aware datetime")
    return value.astimezone(UTC)


def _validate_lease(lease: Any) -> None:
    if not isinstance(lease, ConcurrencyLease):
        raise ConcurrencyValidationError("lease must be a ConcurrencyLease")
    if lease.fencing_token < 1:
        raise ConcurrencyValidationError("lease fencing_token must be positive")


def _to_lease(row: ScheduleConcurrencyLock) -> ConcurrencyLease:
    return ConcurrencyLease(
        schedule_id=UUID(row.schedule_id),
        task_id=UUID(row.task_id),
        lease_token=UUID(row.lease_token),
        fencing_token=row.fencing_token,
        acquired_at=row.acquired_at,
        expires_at=row.expires_at,
    )
