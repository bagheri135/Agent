"""Minute-aligned scheduler polling and bounded lateness semantics.

This component emits due-occurrence intents only. Durable admission and duplicate
suppression are separate boundaries owned by Dispatch and the idempotency roadmap task.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Event
from time import sleep

from agent.db.session import Database
from agent.schedules import ScheduleRecord, ScheduleService, next_fire_time

_MINUTE = timedelta(minutes=1)
_MAX_OCCURRENCES_PER_SCHEDULE_PER_TICK = 60
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DueOccurrence:
    """One calculated Schedule occurrence, expressed as a UTC instant."""

    schedule: ScheduleRecord
    scheduled_for: datetime


@dataclass(frozen=True, slots=True)
class TickResult:
    """Summary of one minute window evaluation."""

    window_start: datetime
    window_end: datetime
    due_count: int
    schedule_errors: int


class MinuteScheduler:
    """Evaluate active schedules on minute boundaries and emit due intents.

    The callback must only submit an intent to a durable boundary; it must not execute
    Agent code. Repeated delivery is possible until the idempotency task adds atomic
    occurrence-key deduplication. This class deliberately makes no exactly-once claim.
    """

    def __init__(
        self,
        database: Database,
        on_due: Callable[[DueOccurrence], None],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        wait: Callable[[float], None] = sleep,
    ) -> None:
        self._database = database
        self._on_due = on_due
        self._clock = clock
        self._wait = wait

    def run_tick(self, now: datetime | None = None) -> TickResult:
        """Evaluate the last completed minute, with no unbounded catch-up."""
        current = _utc(now if now is not None else self._clock())
        window_end = current.replace(second=0, microsecond=0)
        window_start = window_end - _MINUTE
        due_count = 0
        schedule_errors = 0

        with self._database.session_scope() as session:
            schedules = ScheduleService(session).list_schedules(include_inactive=False)

        for schedule in schedules:
            try:
                occurrence = next_fire_time(
                    schedule.schedule_kind,
                    schedule.trigger_document,
                    schedule.timezone,
                    window_start,
                )
                emitted = 0
                while occurrence is not None and occurrence <= window_end:
                    if emitted >= _MAX_OCCURRENCES_PER_SCHEDULE_PER_TICK:
                        raise RuntimeError("schedule exceeded per-tick occurrence bound")
                    self._on_due(DueOccurrence(schedule, occurrence))
                    due_count += 1
                    emitted += 1
                    occurrence = next_fire_time(
                        schedule.schedule_kind,
                        schedule.trigger_document,
                        schedule.timezone,
                        occurrence,
                    )
            except Exception:
                schedule_errors += 1
                logger.exception("Minute scheduler failed for schedule_id=%s", schedule.schedule_id)

        return TickResult(window_start, window_end, due_count, schedule_errors)

    def run_forever(self, stop_event: Event) -> None:
        """Wait for each next UTC minute boundary and evaluate one completed window."""
        last_window_end: datetime | None = None
        while not stop_event.is_set():
            now = _utc(self._clock())
            next_boundary = now.replace(second=0, microsecond=0) + _MINUTE
            delay = max(0.0, (next_boundary - now).total_seconds())
            self._wait(delay)
            if stop_event.is_set():
                break
            tick_now = _utc(self._clock())
            window_end = tick_now.replace(second=0, microsecond=0)
            if last_window_end == window_end:
                continue
            # If waking more than one minute late, only the latest completed window is
            # evaluated. Catch-up/recovery of older missed windows is a later roadmap task.
            self.run_tick(tick_now)
            last_window_end = window_end


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("scheduler clock must return a timezone-aware datetime")
    return value.astimezone(UTC)
