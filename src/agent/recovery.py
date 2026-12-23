"""Durable recovery of missed Schedule occurrences after process downtime."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Column, DateTime, ForeignKey, MetaData, String, Table, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from agent.db.session import Database
from agent.schedules import ScheduleRecord, ScheduleService, next_fire_time

_MAX_RECOVERED_OCCURRENCES_PER_SCHEDULE_PER_TICK = 60
logger = logging.getLogger(__name__)

_metadata = MetaData()
_recovery_cursors = Table(
    "schedule_recovery_cursors",
    _metadata,
    Column(
        "schedule_id",
        String(36),
        ForeignKey("schedules.schedule_id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("last_dispatched_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)


@dataclass(frozen=True, slots=True)
class DueOccurrence:
    """One calculated Schedule occurrence, expressed as a UTC instant."""

    schedule: ScheduleRecord
    scheduled_for: datetime


@dataclass(frozen=True, slots=True)
class RecoverySummary:
    """Bounded summary of one recovery pass."""

    due_count: int
    schedule_errors: int
    schedules_with_backlog: int


class ScheduleRecoveryService:
    """Replay missed occurrences from durable per-Schedule dispatch cursors.

    The callback must synchronously persist the occurrence through the durable Dispatch
    boundary. The cursor advances only after the callback succeeds. A crash between
    Dispatch commit and cursor advancement can redeliver an occurrence; Dispatch's
    stable occurrence idempotency key makes that redelivery return the original Task.
    """

    def __init__(
        self,
        database: Database,
        on_due: Callable[[DueOccurrence], None],
    ) -> None:
        self._database = database
        self._on_due = on_due

    def recover_until(self, cutoff: datetime) -> RecoverySummary:
        """Recover occurrences through an inclusive UTC cutoff in bounded per-tick batches."""
        end = _utc(cutoff)
        with self._database.session_scope() as session:
            schedules = ScheduleService(session).list_schedules(include_inactive=False)

        due_count = 0
        schedule_errors = 0
        schedules_with_backlog = 0
        for schedule in schedules:
            try:
                emitted, backlog, failed = self._recover_schedule(schedule, end)
                due_count += emitted
                schedule_errors += int(failed)
                schedules_with_backlog += int(backlog)
            except Exception:
                schedule_errors += 1
                logger.exception(
                    "Schedule recovery failed for schedule_id=%s", schedule.schedule_id
                )
        return RecoverySummary(due_count, schedule_errors, schedules_with_backlog)

    def _recover_schedule(
        self, schedule: ScheduleRecord, cutoff: datetime
    ) -> tuple[int, bool, bool]:
        cursor = self._get_or_create_cursor(schedule)
        emitted = 0
        occurrence = next_fire_time(
            schedule.schedule_kind,
            schedule.trigger_document,
            schedule.timezone,
            cursor,
        )
        while (
            occurrence is not None
            and occurrence <= cutoff
            and emitted < _MAX_RECOVERED_OCCURRENCES_PER_SCHEDULE_PER_TICK
        ):
            try:
                self._on_due(DueOccurrence(schedule, occurrence))
                self._advance_cursor(schedule.schedule_id, occurrence)
            except Exception:
                logger.exception(
                    "Schedule occurrence dispatch failed for schedule_id=%s scheduled_for=%s",
                    schedule.schedule_id,
                    occurrence.isoformat(),
                )
                return emitted, False, True
            cursor = occurrence
            emitted += 1
            occurrence = next_fire_time(
                schedule.schedule_kind,
                schedule.trigger_document,
                schedule.timezone,
                cursor,
            )
        return emitted, occurrence is not None and occurrence <= cutoff, False

    def _get_or_create_cursor(self, schedule: ScheduleRecord) -> datetime:
        dialect = self._database.engine.dialect.name
        insert_statement = _insert_for_dialect(dialect)
        with self._database.session_scope() as session:
            session.execute(
                insert_statement(_recovery_cursors)
                .values(
                    schedule_id=str(schedule.schedule_id),
                    last_dispatched_at=schedule.created_at,
                    updated_at=schedule.created_at,
                )
                .on_conflict_do_nothing(index_elements=[_recovery_cursors.c.schedule_id])
            )
            value = session.scalar(
                select(_recovery_cursors.c.last_dispatched_at).where(
                    _recovery_cursors.c.schedule_id == str(schedule.schedule_id)
                )
            )
        if value is None:
            raise RuntimeError("recovery cursor could not be initialized")
        return _utc(value)

    def _advance_cursor(self, schedule_id: UUID, occurrence: datetime) -> None:
        now = datetime.now(UTC)
        insert_statement = _insert_for_dialect(self._database.engine.dialect.name)
        statement = insert_statement(_recovery_cursors).values(
            schedule_id=str(schedule_id),
            last_dispatched_at=occurrence,
            updated_at=now,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[_recovery_cursors.c.schedule_id],
            set_={
                "last_dispatched_at": statement.excluded.last_dispatched_at,
                "updated_at": now,
            },
            where=_recovery_cursors.c.last_dispatched_at < statement.excluded.last_dispatched_at,
        )
        with self._database.session_scope() as session:
            session.execute(statement)


def _insert_for_dialect(dialect: str) -> Any:
    if dialect == "sqlite":
        return sqlite_insert
    if dialect == "postgresql":
        return pg_insert
    raise RuntimeError(f"unsupported database dialect for recovery: {dialect}")


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("recovery timestamps must be timezone-aware")
    return value.astimezone(UTC)
