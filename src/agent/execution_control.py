"""Cooperative execution deadlines and cancellation for Task Handlers."""

from __future__ import annotations

from threading import Event
from time import monotonic


class ExecutionCancelledError(Exception):
    """Raised when an execution's cancellation signal is set."""


class ExecutionTimeoutError(ExecutionCancelledError):
    """Raised when an execution exceeds its configured deadline."""


class ExecutionContext:
    """Cooperative cancellation/deadline context passed to capable Handlers.

    Handlers must call check_cancelled() at safe interruption points. Python code
    running in-process cannot be forcibly stopped safely by this Runtime.
    """

    def __init__(
        self,
        *,
        timeout_seconds: float | None = None,
        cancellation_event: Event | None = None,
    ) -> None:
        if timeout_seconds is not None and (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be a positive number or None")
        self._deadline = (
            monotonic() + float(timeout_seconds) if timeout_seconds is not None else None
        )
        self._cancelled = cancellation_event or Event()

    @property
    def cancellation_event(self) -> Event:
        """Expose the signal so an orchestrator may request cooperative cancellation."""
        return self._cancelled

    def cancel(self) -> None:
        """Request cooperative cancellation."""
        self._cancelled.set()

    @property
    def timed_out(self) -> bool:
        """Return whether the deadline has elapsed."""
        return self._deadline is not None and monotonic() >= self._deadline

    def check_cancelled(self) -> None:
        """Raise a distinct exception for timeout or external cancellation."""
        if self.timed_out:
            self._cancelled.set()
            raise ExecutionTimeoutError("Task execution exceeded its deadline")
        if self._cancelled.is_set():
            raise ExecutionCancelledError("Task execution was cancelled")
