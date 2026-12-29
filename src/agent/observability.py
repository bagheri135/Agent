"""Real-time status, failure reporting, alerting, and resource monitoring (Phase 8)."""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import threading
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from agent.db.models import Agent, Execution, Task
from agent.secrets import redact

AlertSeverity = Literal["info", "warning", "critical"]

_VALID_SEVERITIES = ("info", "warning", "critical")
_AGENT_STATUSES = ("enabled", "disabled", "archived")
_TASK_STATUSES = ("pending", "queued", "running", "succeeded", "failed", "cancelled")


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.isoformat()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _elapsed_ms(started_at: datetime, now: datetime) -> int:
    delta = (_as_utc(now) - _as_utc(started_at)).total_seconds() * 1000.0
    return max(0, int(round(delta)))


# ---------------------------------------------------------------------------
# p8-agent-status: Real-time Agent & Execution status snapshot
# ---------------------------------------------------------------------------


def collect_agent_status_snapshot(
    session: Session,
    *,
    agent_id: str | None = None,
    active_only: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return real-time status of Agents, their Task counts, and running Executions."""
    ref_now = _as_utc(now) if now is not None else _utc_now()

    agent_stmt = select(Agent).order_by(Agent.created_at.asc())
    if agent_id is not None:
        agent_stmt = agent_stmt.where(Agent.agent_id == agent_id)
    if active_only:
        agent_stmt = agent_stmt.where(Agent.status == "enabled")
    agents = list(session.execute(agent_stmt).scalars().all())
    agent_ids = [a.agent_id for a in agents]

    task_counts_by_agent: dict[str, Counter[str]] = {aid: Counter() for aid in agent_ids}
    task_to_agent: dict[str, str] = {}
    if agent_ids:
        task_rows = session.execute(
            select(Task.task_id, Task.agent_id, Task.status).where(Task.agent_id.in_(agent_ids))
        ).all()
        for tid, aid, status in task_rows:
            task_to_agent[str(tid)] = str(aid)
            task_counts_by_agent[str(aid)][str(status)] += 1

    running_executions: list[dict[str, Any]] = []
    active_exec_counts: Counter[str] = Counter()
    latest_exec_by_agent: dict[str, dict[str, Any]] = {}

    if task_to_agent:
        exec_rows = list(
            session.execute(
                select(Execution)
                .where(Execution.task_id.in_(list(task_to_agent.keys())))
                .order_by(desc(Execution.created_at))
            )
            .scalars()
            .all()
        )
        for ex in exec_rows:
            aid = task_to_agent[ex.task_id]
            if ex.state == "running":
                active_exec_counts[aid] += 1
                running_executions.append(
                    {
                        "execution_id": ex.execution_id,
                        "task_id": ex.task_id,
                        "agent_id": aid,
                        "attempt_number": ex.attempt_number,
                        "worker_id": ex.worker_id,
                        "started_at": _iso(ex.started_at),
                        "elapsed_ms": _elapsed_ms(ex.started_at, ref_now),
                    }
                )
            if aid not in latest_exec_by_agent:
                latest_exec_by_agent[aid] = {
                    "execution_id": ex.execution_id,
                    "task_id": ex.task_id,
                    "attempt_number": ex.attempt_number,
                    "state": ex.state,
                    "worker_id": ex.worker_id,
                    "started_at": _iso(ex.started_at),
                    "finished_at": _iso(ex.finished_at),
                    "duration_ms": ex.duration_ms,
                }

    status_summary: dict[str, int] = dict.fromkeys(_AGENT_STATUSES, 0)
    agent_items: list[dict[str, Any]] = []
    for agent in agents:
        status_summary[agent.status] = status_summary.get(agent.status, 0) + 1
        counts = task_counts_by_agent.get(agent.agent_id, Counter())
        by_status = {s: int(counts.get(s, 0)) for s in _TASK_STATUSES}
        agent_items.append(
            {
                "agent_id": agent.agent_id,
                "name": agent.name,
                "status": agent.status,
                "active_executions": int(active_exec_counts.get(agent.agent_id, 0)),
                "tasks": by_status,
                "latest_execution": latest_exec_by_agent.get(agent.agent_id),
                "updated_at": _iso(agent.updated_at),
            }
        )

    return {
        "generated_at": _iso(ref_now),
        "summary": {
            "total_agents": len(agent_items),
            "by_status": status_summary,
            "running_executions": len(running_executions),
        },
        "agents": agent_items,
        "running_executions": running_executions,
    }


# ---------------------------------------------------------------------------
# p8-failures: Errors, retries, failures, and long-running executions
# ---------------------------------------------------------------------------


def collect_failure_report(
    session: Session,
    *,
    long_running_threshold_ms: int = 30_000,
    limit: int = 50,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Summarize failed Executions, retried Tasks, and long-running Executions."""
    if long_running_threshold_ms < 0:
        raise ValueError("long_running_threshold_ms must be non-negative")
    if limit < 1:
        raise ValueError("limit must be >= 1")

    ref_now = _as_utc(now) if now is not None else _utc_now()

    task_map: dict[str, Task] = {
        t.task_id: t for t in session.execute(select(Task)).scalars().all()
    }

    failed_rows = list(
        session.execute(
            select(Execution)
            .where(Execution.state == "failed")
            .order_by(desc(Execution.finished_at), desc(Execution.created_at))
            .limit(limit)
        )
        .scalars()
        .all()
    )
    failed_executions: list[dict[str, Any]] = []
    for ex in failed_rows:
        task = task_map.get(ex.task_id)
        failed_executions.append(
            {
                "execution_id": ex.execution_id,
                "task_id": ex.task_id,
                "agent_id": task.agent_id if task is not None else None,
                "attempt_number": ex.attempt_number,
                "worker_id": ex.worker_id,
                "duration_ms": ex.duration_ms,
                "started_at": _iso(ex.started_at),
                "finished_at": _iso(ex.finished_at),
                "error": redact(ex.error_document) if ex.error_document is not None else None,
            }
        )

    retried_tasks: list[dict[str, Any]] = []
    for task in task_map.values():
        is_retried = task.attempts_used > 1 or (
            task.status == "queued" and task.attempts_used >= 1
        )
        if not is_retried:
            continue
        retried_tasks.append(
            {
                "task_id": task.task_id,
                "agent_id": task.agent_id,
                "status": task.status,
                "attempts_used": task.attempts_used,
                "next_attempt_at": _iso(task.next_attempt_at),
                "updated_at": _iso(task.updated_at),
            }
        )
    retried_tasks.sort(key=lambda item: item["attempts_used"], reverse=True)
    retried_tasks = retried_tasks[:limit]

    all_running = list(
        session.execute(
            select(Execution)
            .where(Execution.state == "running")
            .order_by(Execution.started_at.asc())
        )
        .scalars()
        .all()
    )
    long_running_active: list[dict[str, Any]] = []
    for ex in all_running:
        elapsed = _elapsed_ms(ex.started_at, ref_now)
        if elapsed >= long_running_threshold_ms:
            task = task_map.get(ex.task_id)
            long_running_active.append(
                {
                    "execution_id": ex.execution_id,
                    "task_id": ex.task_id,
                    "agent_id": task.agent_id if task is not None else None,
                    "attempt_number": ex.attempt_number,
                    "state": ex.state,
                    "worker_id": ex.worker_id,
                    "started_at": _iso(ex.started_at),
                    "elapsed_ms": elapsed,
                }
            )
    long_running_active = long_running_active[:limit]

    slow_completed_rows = list(
        session.execute(
            select(Execution)
            .where(
                Execution.state != "running",
                Execution.duration_ms.is_not(None),
                Execution.duration_ms >= long_running_threshold_ms,
            )
            .order_by(desc(Execution.duration_ms))
            .limit(limit)
        )
        .scalars()
        .all()
    )
    long_running_completed: list[dict[str, Any]] = []
    for ex in slow_completed_rows:
        task = task_map.get(ex.task_id)
        long_running_completed.append(
            {
                "execution_id": ex.execution_id,
                "task_id": ex.task_id,
                "agent_id": task.agent_id if task is not None else None,
                "attempt_number": ex.attempt_number,
                "state": ex.state,
                "worker_id": ex.worker_id,
                "started_at": _iso(ex.started_at),
                "finished_at": _iso(ex.finished_at),
                "duration_ms": ex.duration_ms,
            }
        )

    return {
        "generated_at": _iso(ref_now),
        "summary": {
            "failed_executions": len(failed_executions),
            "retried_tasks": len(retried_tasks),
            "long_running_active": len(long_running_active),
            "long_running_completed": len(long_running_completed),
            "long_running_threshold_ms": long_running_threshold_ms,
        },
        "failed_executions": failed_executions,
        "retried_tasks": retried_tasks,
        "long_running_executions": {
            "active": long_running_active,
            "completed": long_running_completed,
        },
    }


# ---------------------------------------------------------------------------
# p8-alerts: Alerting framework and Notification Events
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class AlertEvent:
    """Immutable-payload notification event emitted by the alerting framework."""

    event_id: str
    rule_name: str
    severity: AlertSeverity
    message: str
    details: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_utc_now)
    acknowledged: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "rule_name": self.rule_name,
            "severity": self.severity,
            "message": self.message,
            "details": dict(self.details),
            "created_at": _iso(self.created_at),
            "acknowledged": self.acknowledged,
        }


AlertSubscriber = Callable[[AlertEvent], Any]


class AlertManager:
    """Thread-safe alert event store with subscriber dispatch and cooldown deduplication."""

    def __init__(self, *, max_events: int = 500) -> None:
        if max_events < 1:
            raise ValueError("max_events must be >= 1")
        self._lock = threading.Lock()
        self._max_events = max_events
        self._events: list[AlertEvent] = []
        self._subscribers: list[AlertSubscriber] = []
        self._last_emitted: dict[str, float] = {}

    def subscribe(self, callback: AlertSubscriber) -> None:
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)

    def unsubscribe(self, callback: AlertSubscriber) -> None:
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    def emit(
        self,
        *,
        rule_name: str,
        severity: AlertSeverity,
        message: str,
        details: Mapping[str, Any] | None = None,
        dedupe_seconds: float = 0.0,
    ) -> AlertEvent | None:
        """Record a redacted AlertEvent and notify all registered subscribers."""
        clean_rule = str(rule_name).strip()
        if not clean_rule:
            raise ValueError("rule_name must not be empty")
        if severity not in _VALID_SEVERITIES:
            raise ValueError(f"Unsupported alert severity: {severity}")

        now = _utc_now()
        now_ts = now.timestamp()
        dedupe_key = f"{clean_rule}:{severity}"

        clean_message = str(redact(str(message)))
        clean_details_raw = redact(dict(details)) if details else {}
        clean_details = (
            clean_details_raw if isinstance(clean_details_raw, dict) else {}
        )

        with self._lock:
            if dedupe_seconds > 0:
                last_ts = self._last_emitted.get(dedupe_key)
                if last_ts is not None and (now_ts - last_ts) < dedupe_seconds:
                    return None
            self._last_emitted[dedupe_key] = now_ts
            event = AlertEvent(
                event_id=str(uuid4()),
                rule_name=clean_rule,
                severity=severity,
                message=clean_message,
                details=clean_details,
                created_at=now,
            )
            self._events.append(event)
            if len(self._events) > self._max_events:
                overflow = len(self._events) - self._max_events
                del self._events[:overflow]
            subscribers = list(self._subscribers)

        for callback in subscribers:
            try:
                callback(event)
            except Exception:
                continue
        return event

    def list_events(
        self,
        *,
        severity: AlertSeverity | None = None,
        acknowledged: bool | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with self._lock:
            items = list(reversed(self._events))
        if severity is not None:
            items = [e for e in items if e.severity == severity]
        if acknowledged is not None:
            items = [e for e in items if e.acknowledged is acknowledged]
        return [e.to_dict() for e in items[: max(0, limit)]]

    def acknowledge(self, event_id: str) -> bool:
        with self._lock:
            for event in self._events:
                if event.event_id == event_id:
                    event.acknowledged = True
                    return True
        return False

    def evaluate_thresholds(
        self,
        *,
        queue_depth: int = 0,
        failed_executions: int = 0,
        long_running_active: int = 0,
        disk_used_percent: float | None = None,
        memory_used_percent: float | None = None,
        max_queue_depth: int = 100,
        max_failed_executions: int = 5,
        max_long_running: int = 3,
        max_disk_used_percent: float = 90.0,
        max_memory_used_percent: float = 90.0,
        dedupe_seconds: float = 60.0,
    ) -> list[AlertEvent]:
        """Evaluate operational thresholds and emit AlertEvents for breaches."""
        emitted: list[AlertEvent] = []
        checks: list[tuple[bool, str, AlertSeverity, str, dict[str, Any]]] = [
            (
                queue_depth >= max_queue_depth,
                "queue_depth_high",
                "warning",
                f"Queue depth ({queue_depth}) reached threshold ({max_queue_depth}).",
                {"queue_depth": queue_depth, "threshold": max_queue_depth},
            ),
            (
                failed_executions >= max_failed_executions,
                "execution_failures_high",
                "critical",
                (
                    f"Failed executions ({failed_executions}) reached threshold "
                    f"({max_failed_executions})."
                ),
                {"failed_executions": failed_executions, "threshold": max_failed_executions},
            ),
            (
                long_running_active >= max_long_running,
                "long_running_executions_high",
                "warning",
                (
                    f"Active long-running executions ({long_running_active}) reached threshold "
                    f"({max_long_running})."
                ),
                {"long_running_active": long_running_active, "threshold": max_long_running},
            ),
            (
                disk_used_percent is not None and disk_used_percent >= max_disk_used_percent,
                "disk_usage_high",
                "warning",
                f"Disk usage ({disk_used_percent}%) reached threshold ({max_disk_used_percent}%).",
                {"disk_used_percent": disk_used_percent, "threshold": max_disk_used_percent},
            ),
            (
                memory_used_percent is not None
                and memory_used_percent >= max_memory_used_percent,
                "memory_usage_high",
                "warning",
                (
                    f"Memory usage ({memory_used_percent}%) reached threshold "
                    f"({max_memory_used_percent}%)."
                ),
                {"memory_used_percent": memory_used_percent, "threshold": max_memory_used_percent},
            ),
        ]
        for triggered, rule_name, severity, message, details in checks:
            if not triggered:
                continue
            event = self.emit(
                rule_name=rule_name,
                severity=severity,
                message=message,
                details=details,
                dedupe_seconds=dedupe_seconds,
            )
            if event is not None:
                emitted.append(event)
        return emitted


# ---------------------------------------------------------------------------
# p8-resource: CPU, RAM, disk, and model resource monitoring
# ---------------------------------------------------------------------------


class ModelUsageTracker:
    """Thread-safe accumulator for LLM / model invocation resource usage."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, str], dict[str, Any]] = {}

    def record(
        self,
        *,
        provider: str,
        model: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        duration_ms: float = 0.0,
        error: bool = False,
    ) -> None:
        if prompt_tokens < 0 or completion_tokens < 0 or duration_ms < 0:
            raise ValueError("Token counts and duration_ms must be non-negative")
        key = (str(redact(provider.strip())), str(redact(model.strip())))
        with self._lock:
            entry = self._entries.setdefault(
                key,
                {
                    "provider": key[0],
                    "model": key[1],
                    "calls": 0,
                    "errors": 0,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "total_duration_ms": 0.0,
                },
            )
            entry["calls"] += 1
            if error:
                entry["errors"] += 1
            entry["prompt_tokens"] += int(prompt_tokens)
            entry["completion_tokens"] += int(completion_tokens)
            entry["total_tokens"] += int(prompt_tokens + completion_tokens)
            entry["total_duration_ms"] = round(
                float(entry["total_duration_ms"] + duration_ms), 3
            )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            items = [dict(v) for v in self._entries.values()]
        total_calls = sum(int(i["calls"]) for i in items)
        total_tokens = sum(int(i["total_tokens"]) for i in items)
        total_errors = sum(int(i["errors"]) for i in items)
        items.sort(key=lambda i: (i["provider"], i["model"]))
        return {
            "total_calls": total_calls,
            "total_tokens": total_tokens,
            "total_errors": total_errors,
            "by_model": items,
        }


def _read_memory_info() -> dict[str, Any]:
    total_bytes: int | None = None
    available_bytes: int | None = None
    rss_bytes: int | None = None

    system = platform.system().lower()
    if system == "windows":
        try:

            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                total_bytes = int(stat.ullTotalPhys)
                available_bytes = int(stat.ullAvailPhys)
        except Exception:
            pass
    else:
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            try:
                parsed: dict[str, int] = {}
                for line in meminfo.read_text(encoding="utf-8").splitlines():
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        parsed[parts[0].rstrip(":")] = int(parts[1]) * 1024
                total_bytes = parsed.get("MemTotal")
                available_bytes = parsed.get("MemAvailable", parsed.get("MemFree"))
            except Exception:
                pass
        statm = Path("/proc/self/statm")
        if statm.exists():
            try:
                fields = statm.read_text(encoding="utf-8").split()
                if len(fields) >= 2 and fields[1].isdigit():
                    page_size = os.sysconf("SC_PAGE_SIZE")
                    rss_bytes = int(fields[1]) * int(page_size)
            except Exception:
                pass

    used_percent: float | None = None
    if total_bytes and available_bytes is not None and total_bytes > 0:
        used_percent = round(((total_bytes - available_bytes) / total_bytes) * 100.0, 2)

    return {
        "total_bytes": total_bytes,
        "available_bytes": available_bytes,
        "used_percent": used_percent,
        "process_rss_bytes": rss_bytes,
    }


def collect_resource_usage(
    *,
    disk_path: str | Path | None = None,
    model_usage: ModelUsageTracker | None = None,
) -> dict[str, Any]:
    """Collect a stdlib-based snapshot of CPU, RAM, disk, and model resource usage."""
    target_path = Path(disk_path) if disk_path is not None else Path.cwd()
    disk_info: dict[str, Any] = {
        "path": str(target_path),
        "total_bytes": None,
        "used_bytes": None,
        "free_bytes": None,
        "used_percent": None,
    }
    try:
        usage = shutil.disk_usage(target_path)
        used_pct = round((usage.used / usage.total) * 100.0, 2) if usage.total > 0 else 0.0
        disk_info = {
            "path": str(target_path),
            "total_bytes": int(usage.total),
            "used_bytes": int(usage.used),
            "free_bytes": int(usage.free),
            "used_percent": used_pct,
        }
    except OSError:
        pass

    load_avg: list[float] | None = None
    if hasattr(os, "getloadavg"):
        try:
            load_avg = [round(v, 3) for v in os.getloadavg()]
        except OSError:
            load_avg = None

    models_snapshot = (
        model_usage.snapshot()
        if model_usage is not None
        else {"total_calls": 0, "total_tokens": 0, "total_errors": 0, "by_model": []}
    )

    return {
        "captured_at": _iso(_utc_now()),
        "cpu": {
            "logical_cores": os.cpu_count(),
            "load_avg": load_avg,
        },
        "memory": _read_memory_info(),
        "disk": disk_info,
        "models": models_snapshot,
    }
