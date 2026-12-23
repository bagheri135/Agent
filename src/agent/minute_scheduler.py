"""Minute-aligned scheduling with durable missed-occurrence recovery."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Event
from time import sleep

from agent.db.session import Database
from agent.recovery import DueOccurrence, ScheduleRecoveryService

_MINUTE = timedelta(minutes=1)


@dataclass(frozen=True, slots=True)
class TickResult:
    """Summary of one minute window evaluation and its recovery pass."""

    window_start: datetime
    window_end: datetime
    due_count: int
    schedule_errors: int
    schedules_with_backlog: int = 0


class MinuteScheduler:
    """Evaluate active schedules through the last completed minute.

    Every process restart resumes from durable per-Schedule recovery cursors. Work is
    bounded per Schedule per tick; remaining backlog is retained for the next tick.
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
        """Recover all due occurrences through the latest completed UTC minute."""
        current = _utc(now if now is not None else self._clock())
        window_end = current.replace(second=0, microsecond=0)
        window_start = window_end - _MINUTE
        summary = ScheduleRecoveryService(self._database, self._on_due).recover_until(
            window_end
        )
        return TickResult(
            window_start,
            window_end,
            summary.due_count,
            summary.schedule_errors,
            summary.schedules_with_backlog,
        )

    def run_forever(self, stop_event: Event) -> None:
        """Wait for each next UTC minute boundary and perform a bounded recovery pass."""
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
            self.run_tick(tick_now)
            last_window_end = window_end


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("scheduler clock must return a timezone-aware datetime")
    return value.astimezone(UTC)
