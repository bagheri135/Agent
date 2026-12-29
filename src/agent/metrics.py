"""Execution, queue, Worker, and system health metrics (p8-metrics).

Provides a thread-safe in-process ``MetricsRegistry`` supporting counters,
gauges, and latency observations, a read-only ``collect_system_metrics``
snapshot builder over the database and ``WorkerManager``, and a Prometheus
text exposition renderer. All metric labels pass through secret-key checks and
redaction so sensitive data cannot leak into metric payloads.
"""

from __future__ import annotations

import math
import threading
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agent.db.models import Agent, Execution, Task
from agent.secrets import REDACTED, is_secret_key_name, redact
from agent.worker import WorkerManager

_MAX_LABEL_LEN = 128

_AGENT_STATUSES = ("enabled", "disabled", "archived")
_TASK_STATUSES = ("pending", "queued", "running", "succeeded", "failed", "cancelled")
_EXECUTION_STATES = ("running", "succeeded", "failed", "cancelled")
_WORKER_STATES = ("starting", "registering", "ready", "draining", "stopped")


def _sanitize_labels(labels: Mapping[str, Any] | None) -> tuple[tuple[str, str], ...]:
    if not labels:
        return ()
    pairs: list[tuple[str, str]] = []
    for key, value in labels.items():
        key_str = str(key).strip()
        if not key_str:
            continue
        if is_secret_key_name(key_str):
            pairs.append((key_str, REDACTED))
        else:
            raw_val = str(value)
            cleaned = redact(raw_val)
            if len(cleaned) > _MAX_LABEL_LEN:
                cleaned = cleaned[:_MAX_LABEL_LEN]
            pairs.append((key_str, cleaned))
    pairs.sort(key=lambda item: item[0])
    return tuple(pairs)


def _format_prom_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    rendered: list[str] = []
    for key, value in labels:
        safe_key = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in key)
        if safe_key and safe_key[0].isdigit():
            safe_key = f"_{safe_key}"
        escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        rendered.append(f'{safe_key}="{escaped}"')
    return "{" + ",".join(rendered) + "}"


@dataclass(slots=True)
class _HistogramState:
    count: int = 0
    total: float = 0.0
    minimum: float = math.inf
    maximum: float = -math.inf

    def observe(self, value: float) -> None:
        self.count += 1
        self.total += value
        if value < self.minimum:
            self.minimum = value
        if value > self.maximum:
            self.maximum = value

    def as_dict(self) -> dict[str, float | int]:
        if self.count == 0:
            return {"count": 0, "sum": 0.0, "min": 0.0, "max": 0.0, "avg": 0.0}
        return {
            "count": self.count,
            "sum": round(self.total, 3),
            "min": round(self.minimum, 3),
            "max": round(self.maximum, 3),
            "avg": round(self.total / self.count, 3),
        }


class MetricsRegistry:
    """Thread-safe in-process registry for counters, gauges, and observations."""

    def __init__(self, *, start_time: float | None = None) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._observations: dict[tuple[str, tuple[tuple[str, str], ...]], _HistogramState] = {}
        self._start_time = time.monotonic() if start_time is None else start_time

    @property
    def uptime_seconds(self) -> float:
        """Return elapsed monotonic seconds since registry initialization."""
        return round(max(0.0, time.monotonic() - self._start_time), 3)

    def increment(
        self,
        name: str,
        value: float = 1.0,
        *,
        labels: Mapping[str, Any] | None = None,
    ) -> None:
        """Increment a monotonic counter."""
        if not math.isfinite(value) or value < 0:
            raise ValueError("counter increment must be a finite non-negative number")
        key = (name, _sanitize_labels(labels))
        with self._lock:
            self._counters[key] = self._counters.get(key, 0.0) + float(value)

    def set_gauge(
        self,
        name: str,
        value: float,
        *,
        labels: Mapping[str, Any] | None = None,
    ) -> None:
        """Set the current value of a gauge."""
        if not math.isfinite(value):
            raise ValueError("gauge value must be finite")
        key = (name, _sanitize_labels(labels))
        with self._lock:
            self._gauges[key] = float(value)

    def observe(
        self,
        name: str,
        value: float,
        *,
        labels: Mapping[str, Any] | None = None,
    ) -> None:
        """Record a non-negative measurement (e.g. duration in milliseconds)."""
        if not math.isfinite(value) or value < 0:
            raise ValueError("observation value must be a finite non-negative number")
        key = (name, _sanitize_labels(labels))
        with self._lock:
            state = self._observations.get(key)
            if state is None:
                state = _HistogramState()
                self._observations[key] = state
            state.observe(float(value))

    def snapshot(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of all recorded metrics."""
        with self._lock:
            counters = [
                {"name": name, "labels": dict(labels), "value": val}
                for (name, labels), val in sorted(self._counters.items())
            ]
            gauges = [
                {"name": name, "labels": dict(labels), "value": val}
                for (name, labels), val in sorted(self._gauges.items())
            ]
            observations = [
                {"name": name, "labels": dict(labels), **state.as_dict()}
                for (name, labels), state in sorted(self._observations.items())
            ]
        return {
            "uptime_seconds": self.uptime_seconds,
            "counters": counters,
            "gauges": gauges,
            "observations": observations,
        }


def collect_system_metrics(
    *,
    session: Session | None = None,
    worker_manager: WorkerManager | None = None,
    registry: MetricsRegistry | None = None,
) -> dict[str, Any]:
    """Build a unified snapshot of execution, queue, Worker, and health metrics."""
    agent_counts: dict[str, int] = dict.fromkeys(_AGENT_STATUSES, 0)
    task_counts: dict[str, int] = dict.fromkeys(_TASK_STATUSES, 0)
    execution_counts: dict[str, int] = dict.fromkeys(_EXECUTION_STATES, 0)
    avg_duration_ms = 0.0
    max_duration_ms = 0.0
    db_status = "unconfigured"

    if session is not None:
        try:
            for status, count in session.execute(
                select(Agent.status, func.count()).group_by(Agent.status)
            ).all():
                agent_counts[str(status)] = int(count)

            for status, count in session.execute(
                select(Task.status, func.count()).group_by(Task.status)
            ).all():
                task_counts[str(status)] = int(count)

            for state, count in session.execute(
                select(Execution.state, func.count()).group_by(Execution.state)
            ).all():
                execution_counts[str(state)] = int(count)

            avg_val, max_val = session.execute(
                select(func.avg(Execution.duration_ms), func.max(Execution.duration_ms)).where(
                    Execution.duration_ms.is_not(None)
                )
            ).one()
            avg_duration_ms = round(float(avg_val), 3) if avg_val is not None else 0.0
            max_duration_ms = round(float(max_val), 3) if max_val is not None else 0.0
            db_status = "ok"
        except Exception:
            db_status = "unavailable"

    worker_counts: dict[str, int] = dict.fromkeys(_WORKER_STATES, 0)
    total_capacity = 0
    total_occupied = 0
    if worker_manager is not None:
        workers = worker_manager.list_workers()
        state_tally = Counter(w.state for w in workers)
        for state, count in state_tally.items():
            worker_counts[str(state)] = int(count)
        total_capacity = sum(w.capacity for w in workers)
        total_occupied = sum(w.occupied for w in workers)

    total_workers = sum(worker_counts.values())
    free_capacity = max(0, total_capacity - total_occupied)
    overall_status = "degraded" if db_status == "unavailable" else "ok"

    runtime = registry.snapshot() if registry is not None else {
        "uptime_seconds": 0.0,
        "counters": [],
        "gauges": [],
        "observations": [],
    }

    return {
        "health": {
            "status": overall_status,
            "database": db_status,
            "uptime_seconds": runtime["uptime_seconds"],
        },
        "agents": {
            "total": sum(agent_counts.values()),
            "by_status": agent_counts,
        },
        "queue": {
            "total_tasks": sum(task_counts.values()),
            "by_status": task_counts,
            "depth": task_counts.get("queued", 0),
        },
        "executions": {
            "total": sum(execution_counts.values()),
            "by_state": execution_counts,
            "avg_duration_ms": avg_duration_ms,
            "max_duration_ms": max_duration_ms,
        },
        "workers": {
            "total": total_workers,
            "by_state": worker_counts,
            "capacity": total_capacity,
            "occupied": total_occupied,
            "free_capacity": free_capacity,
        },
        "runtime": {
            "counters": runtime["counters"],
            "gauges": runtime["gauges"],
            "observations": runtime["observations"],
        },
    }


def render_prometheus(snapshot: Mapping[str, Any]) -> str:
    """Render a ``collect_system_metrics`` snapshot in Prometheus text format."""
    lines: list[str] = []

    health = snapshot.get("health", {})
    up_val = 1 if health.get("status") == "ok" else 0
    lines.append("# TYPE agent_up gauge")
    lines.append(f"agent_up {up_val}")
    lines.append("# TYPE agent_uptime_seconds gauge")
    lines.append(f"agent_uptime_seconds {health.get('uptime_seconds', 0.0)}")

    agents = snapshot.get("agents", {})
    lines.append("# TYPE agent_agents_total gauge")
    for status, count in sorted(agents.get("by_status", {}).items()):
        label_str = _format_prom_labels(_sanitize_labels({"status": status}))
        lines.append(f"agent_agents_total{label_str} {count}")

    queue = snapshot.get("queue", {})
    lines.append("# TYPE agent_queue_tasks gauge")
    for status, count in sorted(queue.get("by_status", {}).items()):
        label_str = _format_prom_labels(_sanitize_labels({"status": status}))
        lines.append(f"agent_queue_tasks{label_str} {count}")
    lines.append("# TYPE agent_queue_depth gauge")
    lines.append(f"agent_queue_depth {queue.get('depth', 0)}")

    executions = snapshot.get("executions", {})
    lines.append("# TYPE agent_executions_total gauge")
    for state, count in sorted(executions.get("by_state", {}).items()):
        label_str = _format_prom_labels(_sanitize_labels({"state": state}))
        lines.append(f"agent_executions_total{label_str} {count}")
    lines.append("# TYPE agent_execution_duration_ms_avg gauge")
    lines.append(f"agent_execution_duration_ms_avg {executions.get('avg_duration_ms', 0.0)}")
    lines.append("# TYPE agent_execution_duration_ms_max gauge")
    lines.append(f"agent_execution_duration_ms_max {executions.get('max_duration_ms', 0.0)}")

    workers = snapshot.get("workers", {})
    lines.append("# TYPE agent_workers_total gauge")
    for state, count in sorted(workers.get("by_state", {}).items()):
        label_str = _format_prom_labels(_sanitize_labels({"state": state}))
        lines.append(f"agent_workers_total{label_str} {count}")
    lines.append("# TYPE agent_workers_capacity gauge")
    lines.append(f"agent_workers_capacity {workers.get('capacity', 0)}")
    lines.append("# TYPE agent_workers_occupied gauge")
    lines.append(f"agent_workers_occupied {workers.get('occupied', 0)}")
    lines.append("# TYPE agent_workers_free_capacity gauge")
    lines.append(f"agent_workers_free_capacity {workers.get('free_capacity', 0)}")

    runtime = snapshot.get("runtime", {})
    seen_types: set[str] = set()
    for item in runtime.get("counters", []):
        metric_name = f"agent_{item['name']}"
        if metric_name not in seen_types:
            lines.append(f"# TYPE {metric_name} counter")
            seen_types.add(metric_name)
        label_str = _format_prom_labels(_sanitize_labels(item.get("labels")))
        lines.append(f"{metric_name}{label_str} {item['value']}")

    for item in runtime.get("gauges", []):
        metric_name = f"agent_{item['name']}"
        if metric_name not in seen_types:
            lines.append(f"# TYPE {metric_name} gauge")
            seen_types.add(metric_name)
        label_str = _format_prom_labels(_sanitize_labels(item.get("labels")))
        lines.append(f"{metric_name}{label_str} {item['value']}")

    for item in runtime.get("observations", []):
        base_name = f"agent_{item['name']}"
        label_str = _format_prom_labels(_sanitize_labels(item.get("labels")))
        if base_name not in seen_types:
            lines.append(f"# TYPE {base_name}_count counter")
            lines.append(f"# TYPE {base_name}_sum counter")
            seen_types.add(base_name)
        lines.append(f"{base_name}_count{label_str} {item['count']}")
        lines.append(f"{base_name}_sum{label_str} {item['sum']}")

    return "\n".join(lines) + "\n"
