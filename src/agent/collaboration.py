"""Multi-agent messaging, delegation, planning, coordination, guardrails, and audit (Phase 10)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from agent.audit import AuditEventType, AuditLog, AuditOutcome
from agent.secrets import redact

MessageKind = Literal["request", "response", "event", "handoff", "error"]
SubtaskStatus = Literal[
    "pending",
    "ready",
    "running",
    "succeeded",
    "failed",
    "blocked",
    "cancelled",
]
_VALID_MESSAGE_KINDS = ("request", "response", "event", "handoff", "error")


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _safe_actor(value: str) -> str:
    cleaned = "".join(
        ch if (ch.isalnum() or ch in "._:@-") else "_" for ch in str(redact(value)).strip()
    )
    if not cleaned or not cleaned[0].isalnum():
        cleaned = f"agent-{cleaned}" if cleaned else "agent-unknown"
    return cleaned[:128]


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class CollaborationError(RuntimeError):
    """Base error for multi-agent collaboration and orchestration."""


class DelegationDepthExceededError(CollaborationError):
    """Raised when delegation chain exceeds max_depth."""


class DelegationLoopError(CollaborationError):
    """Raised when delegation creates a cycle or disallowed self-delegation."""


class DelegationLimitExceededError(CollaborationError):
    """Raised when total delegations within a mission exceed max_delegations."""


class DelegationTimeoutError(CollaborationError):
    """Raised when a delegation or mission exceeds max_duration_seconds."""


class CoordinationCycleError(CollaborationError):
    """Raised when a MissionPlan dependency graph contains a cycle or missing node."""


# ---------------------------------------------------------------------------
# p10-messaging: Inter-agent messaging contract & bus
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AgentMessage:
    """Normalized message exchanged between Agents."""

    message_id: str
    sender_id: str
    recipient_id: str
    kind: MessageKind
    payload: dict[str, Any]
    correlation_id: str
    reply_to: str | None = None
    created_at: datetime = field(default_factory=_utc_now)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in _VALID_MESSAGE_KINDS:
            raise ValueError(f"Unsupported message kind: {self.kind}")
        if not self.sender_id.strip() or not self.recipient_id.strip():
            raise ValueError("sender_id and recipient_id must not be empty")

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "sender_id": self.sender_id,
            "recipient_id": self.recipient_id,
            "kind": self.kind,
            "payload": redact(self.payload),
            "correlation_id": self.correlation_id,
            "reply_to": self.reply_to,
            "created_at": self.created_at.isoformat(),
            "metadata": redact(self.metadata),
        }


MessageHandler = Callable[[AgentMessage], Any]


class AgentMessageBus:
    """Thread-safe in-memory message bus for inter-agent communication."""

    def __init__(self, *, max_history: int = 1000) -> None:
        if max_history < 1:
            raise ValueError("max_history must be >= 1")
        self._lock = threading.Lock()
        self._max_history = max_history
        self._inboxes: dict[str, deque[AgentMessage]] = defaultdict(deque)
        self._history: deque[AgentMessage] = deque()
        self._handlers: dict[str, list[MessageHandler]] = defaultdict(list)

    def subscribe(self, agent_id: str, handler: MessageHandler) -> None:
        with self._lock:
            if handler not in self._handlers[agent_id]:
                self._handlers[agent_id].append(handler)

    def send(
        self,
        *,
        sender_id: str,
        recipient_id: str,
        kind: MessageKind,
        payload: Mapping[str, Any],
        correlation_id: str | None = None,
        reply_to: str | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> AgentMessage:
        redacted_payload = redact(dict(payload))
        redacted_meta = redact(dict(metadata)) if metadata else {}
        message = AgentMessage(
            message_id=str(uuid4()),
            sender_id=sender_id,
            recipient_id=recipient_id,
            kind=kind,
            payload=redacted_payload if isinstance(redacted_payload, dict) else {},
            correlation_id=correlation_id or str(uuid4()),
            reply_to=reply_to,
            metadata=redacted_meta if isinstance(redacted_meta, dict) else {},
        )
        with self._lock:
            self._inboxes[recipient_id].append(message)
            self._history.append(message)
            while len(self._history) > self._max_history:
                self._history.popleft()
            handlers = list(self._handlers.get(recipient_id, ()))

        for handler in handlers:
            try:
                handler(message)
            except Exception:
                continue
        return message

    def receive(self, agent_id: str, *, limit: int = 50) -> list[AgentMessage]:
        items: list[AgentMessage] = []
        with self._lock:
            inbox = self._inboxes.get(agent_id)
            if not inbox:
                return []
            while inbox and len(items) < max(0, limit):
                items.append(inbox.popleft())
        return items

    def history(self, *, correlation_id: str | None = None) -> list[AgentMessage]:
        with self._lock:
            if correlation_id is None:
                return list(self._history)
            return [m for m in self._history if m.correlation_id == correlation_id]


# ---------------------------------------------------------------------------
# p10-groups: Groups and specialized agent roles
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AgentMember:
    """Membership entry binding an Agent to a specialized role inside a group."""

    agent_id: str
    role: str
    capabilities: frozenset[str] = field(default_factory=frozenset)
    priority: int = 1


@dataclass(slots=True)
class AgentGroup:
    """Named team of Agents organized by role and capability."""

    group_id: str
    name: str
    description: str = ""
    members: dict[str, AgentMember] = field(default_factory=dict)


class GroupRegistry:
    """Registry managing AgentGroups, roles, and capability-based lookup."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._groups: dict[str, AgentGroup] = {}

    def create_group(
        self,
        group_id: str,
        name: str,
        *,
        description: str = "",
        members: Sequence[AgentMember] = (),
    ) -> AgentGroup:
        if not group_id.strip() or not name.strip():
            raise ValueError("group_id and name must not be empty")
        group = AgentGroup(
            group_id=group_id,
            name=name,
            description=description,
            members={m.agent_id: m for m in members},
        )
        with self._lock:
            self._groups[group_id] = group
        return group

    def get_group(self, group_id: str) -> AgentGroup:
        with self._lock:
            group = self._groups.get(group_id)
        if group is None:
            raise KeyError(f"AgentGroup '{group_id}' not found.")
        return group

    def add_member(self, group_id: str, member: AgentMember) -> None:
        with self._lock:
            group = self._groups.get(group_id)
            if group is None:
                raise KeyError(f"AgentGroup '{group_id}' not found.")
            group.members[member.agent_id] = member

    def remove_member(self, group_id: str, agent_id: str) -> bool:
        with self._lock:
            group = self._groups.get(group_id)
            if group is None:
                raise KeyError(f"AgentGroup '{group_id}' not found.")
            return group.members.pop(agent_id, None) is not None

    def find_members(
        self,
        group_id: str,
        *,
        role: str | None = None,
        capability: str | None = None,
    ) -> list[AgentMember]:
        group = self.get_group(group_id)
        matches: list[AgentMember] = []
        for member in group.members.values():
            if role is not None and member.role != role:
                continue
            if capability is not None and capability not in member.capabilities:
                continue
            matches.append(member)
        matches.sort(key=lambda m: (m.priority, m.agent_id))
        return matches


# ---------------------------------------------------------------------------
# p10-audit: Decision chain & collaboration audit trail
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DecisionRecord:
    """One redacted decision entry in a multi-agent collaboration chain."""

    record_id: str
    correlation_id: str
    actor_id: str
    target_agent_id: str | None
    action: str
    outcome: str
    reason: str
    depth: int
    details: dict[str, Any] = field(default_factory=dict)
    occurred_at: datetime = field(default_factory=_utc_now)


class DecisionAuditTrail:
    """Records multi-agent decision chains and optionally mirrors them to AuditLog."""

    def __init__(self, *, audit_log: AuditLog | None = None) -> None:
        self._lock = threading.Lock()
        self._audit_log = audit_log
        self._records: list[DecisionRecord] = []

    def record(
        self,
        *,
        correlation_id: str,
        actor_id: str,
        target_agent_id: str | None,
        action: str,
        outcome: AuditOutcome,
        reason: str,
        depth: int = 0,
        details: Mapping[str, Any] | None = None,
        security_violation: bool = False,
    ) -> DecisionRecord:
        now = _utc_now()
        clean_reason = str(redact(reason))
        clean_details_raw = redact(dict(details)) if details else {}
        clean_details = clean_details_raw if isinstance(clean_details_raw, dict) else {}
        entry = DecisionRecord(
            record_id=str(uuid4()),
            correlation_id=correlation_id,
            actor_id=actor_id,
            target_agent_id=target_agent_id,
            action=action,
            outcome=str(outcome),
            reason=clean_reason,
            depth=depth,
            details=clean_details,
            occurred_at=now,
        )
        with self._lock:
            self._records.append(entry)

        if self._audit_log is not None:
            event_type = (
                AuditEventType.SECURITY_VIOLATION
                if security_violation
                else AuditEventType.TOOL_INVOCATION
            )
            audit_details: dict[str, object] = {
                "correlation_id": correlation_id,
                "depth": depth,
            }
            if target_agent_id is not None:
                audit_details["target_agent_id"] = target_agent_id
            for key, value in list(clean_details.items())[:8]:
                if isinstance(value, (str, int, float, bool)) or value is None:
                    audit_details[str(key)] = value
                else:
                    audit_details[str(key)] = str(value)
            self._audit_log.append(
                event_type=event_type,
                occurred_at=now,
                actor_id=_safe_actor(actor_id),
                agent_id=_safe_actor(target_agent_id) if target_agent_id else None,
                action=action,
                outcome=outcome,
                reason=clean_reason,
                resource=correlation_id,
                details=audit_details,
            )
        return entry

    def get_chain(self, correlation_id: str | None = None) -> list[DecisionRecord]:
        with self._lock:
            if correlation_id is None:
                return list(self._records)
            return [r for r in self._records if r.correlation_id == correlation_id]


# ---------------------------------------------------------------------------
# p10-guardrails: Delegation depth, loop, timeout, and resource limits
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DelegationGuardrails:
    """Limits preventing runaway delegation chains, loops, and resource exhaustion."""

    max_depth: int = 4
    max_delegations: int = 25
    max_duration_seconds: float = 120.0
    allow_self_delegation: bool = False

    def __post_init__(self) -> None:
        if self.max_depth < 1:
            raise ValueError("max_depth must be >= 1")
        if self.max_delegations < 1:
            raise ValueError("max_delegations must be >= 1")
        if self.max_duration_seconds <= 0:
            raise ValueError("max_duration_seconds must be > 0")


# ---------------------------------------------------------------------------
# p10-delegation: Task delegation & result handoff between agents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DelegationRequest:
    """Request to delegate work from one Agent to another."""

    from_agent_id: str
    to_agent_id: str
    task_payload: dict[str, Any]
    correlation_id: str = field(default_factory=lambda: str(uuid4()))
    depth: int = 1
    ancestors: tuple[str, ...] = ()
    started_monotonic: float = field(default_factory=time.monotonic)


@dataclass(frozen=True, slots=True)
class DelegationResult:
    """Outcome handed back from a delegated Agent."""

    ok: bool
    from_agent_id: str
    to_agent_id: str
    correlation_id: str
    result: Any = None
    error: str | None = None
    latency_ms: float = 0.0


DelegationHandler = Callable[[DelegationRequest], Any]


class DelegationManager:
    """Executes guarded inter-agent task delegation with messaging and audit."""

    def __init__(
        self,
        *,
        bus: AgentMessageBus | None = None,
        guardrails: DelegationGuardrails | None = None,
        audit_trail: DecisionAuditTrail | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._bus = bus if bus is not None else AgentMessageBus()
        self._guardrails = guardrails if guardrails is not None else DelegationGuardrails()
        self._audit = audit_trail if audit_trail is not None else DecisionAuditTrail()
        self._counts: dict[str, int] = defaultdict(int)

    def _check_guardrails(self, req: DelegationRequest) -> None:
        g = self._guardrails
        if not g.allow_self_delegation and req.from_agent_id == req.to_agent_id:
            self._audit.record(
                correlation_id=req.correlation_id,
                actor_id=req.from_agent_id,
                target_agent_id=req.to_agent_id,
                action="delegate.task",
                outcome=AuditOutcome.DENIED,
                reason="self-delegation is not allowed",
                depth=req.depth,
                security_violation=True,
            )
            raise DelegationLoopError(
                f"Agent '{req.from_agent_id}' cannot delegate to itself."
            )
        if req.to_agent_id in req.ancestors or req.from_agent_id == req.to_agent_id:
            self._audit.record(
                correlation_id=req.correlation_id,
                actor_id=req.from_agent_id,
                target_agent_id=req.to_agent_id,
                action="delegate.task",
                outcome=AuditOutcome.DENIED,
                reason="delegation cycle detected",
                depth=req.depth,
                details={"ancestors": list(req.ancestors)},
                security_violation=True,
            )
            raise DelegationLoopError(
                f"Delegation loop detected targeting '{req.to_agent_id}'."
            )
        if req.depth > g.max_depth:
            self._audit.record(
                correlation_id=req.correlation_id,
                actor_id=req.from_agent_id,
                target_agent_id=req.to_agent_id,
                action="delegate.task",
                outcome=AuditOutcome.DENIED,
                reason=f"depth {req.depth} exceeds max_depth {g.max_depth}",
                depth=req.depth,
                security_violation=True,
            )
            raise DelegationDepthExceededError(
                f"Delegation depth {req.depth} exceeds max_depth {g.max_depth}."
            )
        elapsed = time.monotonic() - req.started_monotonic
        if elapsed > g.max_duration_seconds:
            self._audit.record(
                correlation_id=req.correlation_id,
                actor_id=req.from_agent_id,
                target_agent_id=req.to_agent_id,
                action="delegate.task",
                outcome=AuditOutcome.DENIED,
                reason="delegation time budget exceeded",
                depth=req.depth,
                security_violation=True,
            )
            raise DelegationTimeoutError(
                f"Delegation exceeded max_duration_seconds ({g.max_duration_seconds}s)."
            )
        with self._lock:
            current = self._counts[req.correlation_id]
            if current + 1 > g.max_delegations:
                exceeded = True
            else:
                self._counts[req.correlation_id] = current + 1
                exceeded = False
        if exceeded:
            self._audit.record(
                correlation_id=req.correlation_id,
                actor_id=req.from_agent_id,
                target_agent_id=req.to_agent_id,
                action="delegate.task",
                outcome=AuditOutcome.DENIED,
                reason=f"delegation count exceeds max_delegations {g.max_delegations}",
                depth=req.depth,
                security_violation=True,
            )
            raise DelegationLimitExceededError(
                f"Delegation limit exceeded ({g.max_delegations})."
            )

    def delegate(
        self,
        request: DelegationRequest,
        handler: DelegationHandler,
    ) -> DelegationResult:
        """Validate guardrails, send handoff messages, invoke handler, and audit outcome."""
        self._check_guardrails(request)
        outbound = self._bus.send(
            sender_id=request.from_agent_id,
            recipient_id=request.to_agent_id,
            kind="handoff",
            payload=request.task_payload,
            correlation_id=request.correlation_id,
            metadata={"depth": request.depth},
        )
        start = time.perf_counter()
        try:
            output = handler(request)
        except Exception as exc:
            latency_ms = round((time.perf_counter() - start) * 1000.0, 3)
            err_text = str(redact(str(exc)))
            self._bus.send(
                sender_id=request.to_agent_id,
                recipient_id=request.from_agent_id,
                kind="error",
                payload={"error": err_text},
                correlation_id=request.correlation_id,
                reply_to=outbound.message_id,
            )
            self._audit.record(
                correlation_id=request.correlation_id,
                actor_id=request.from_agent_id,
                target_agent_id=request.to_agent_id,
                action="delegate.task",
                outcome=AuditOutcome.FAILED,
                reason=err_text,
                depth=request.depth,
                details={"latency_ms": latency_ms},
            )
            return DelegationResult(
                ok=False,
                from_agent_id=request.from_agent_id,
                to_agent_id=request.to_agent_id,
                correlation_id=request.correlation_id,
                error=err_text,
                latency_ms=latency_ms,
            )

        latency_ms = round((time.perf_counter() - start) * 1000.0, 3)
        self._bus.send(
            sender_id=request.to_agent_id,
            recipient_id=request.from_agent_id,
            kind="response",
            payload={"result": output},
            correlation_id=request.correlation_id,
            reply_to=outbound.message_id,
        )
        self._audit.record(
            correlation_id=request.correlation_id,
            actor_id=request.from_agent_id,
            target_agent_id=request.to_agent_id,
            action="delegate.task",
            outcome=AuditOutcome.ALLOWED,
            reason="delegation completed",
            depth=request.depth,
            details={"latency_ms": latency_ms},
        )
        return DelegationResult(
            ok=True,
            from_agent_id=request.from_agent_id,
            to_agent_id=request.to_agent_id,
            correlation_id=request.correlation_id,
            result=output,
            latency_ms=latency_ms,
        )


# ---------------------------------------------------------------------------
# p10-planning & p10-coordination: Mission decomposition & dependency ordering
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Subtask:
    """One trackable node in a MissionPlan DAG."""

    subtask_id: str
    title: str
    assigned_agent_id: str | None = None
    required_role: str | None = None
    depends_on: tuple[str, ...] = ()
    status: SubtaskStatus = "pending"
    input_payload: dict[str, Any] = field(default_factory=dict)
    result: Any = None
    error: str | None = None


@dataclass(slots=True)
class MissionPlan:
    """Decomposed multi-step mission with explicit subtask dependencies."""

    mission_id: str
    root_agent_id: str
    objective: str
    subtasks: dict[str, Subtask] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_utc_now)
    status: str = "pending"


def topological_order(plan: MissionPlan) -> list[Subtask]:
    """Return subtasks in deterministic dependency order or raise CoordinationCycleError."""
    in_degree: dict[str, int] = {}
    dependents: dict[str, list[str]] = defaultdict(list)

    for sid in plan.subtasks:
        in_degree[sid] = 0
    for sid, subtask in plan.subtasks.items():
        for dep in subtask.depends_on:
            if dep not in plan.subtasks:
                raise CoordinationCycleError(
                    f"Subtask '{sid}' depends on missing subtask '{dep}'."
                )
            in_degree[sid] += 1
            dependents[dep].append(sid)

    queue: deque[str] = deque(sorted(sid for sid, deg in in_degree.items() if deg == 0))
    ordered: list[Subtask] = []
    while queue:
        current = queue.popleft()
        ordered.append(plan.subtasks[current])
        for nxt in sorted(dependents.get(current, ())):
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if len(ordered) != len(plan.subtasks):
        raise CoordinationCycleError(
            f"MissionPlan '{plan.mission_id}' contains a dependency cycle."
        )
    return ordered


def ready_subtasks(plan: MissionPlan) -> list[Subtask]:
    """Return pending subtasks whose dependencies have all succeeded."""
    ready: list[Subtask] = []
    for subtask in plan.subtasks.values():
        if subtask.status != "pending":
            continue
        if all(plan.subtasks[dep].status == "succeeded" for dep in subtask.depends_on):
            ready.append(subtask)
    ready.sort(key=lambda s: s.subtask_id)
    return ready


class MissionPlanner:
    """Builds and validates MissionPlans from subtask specifications."""

    def create_plan(
        self,
        *,
        root_agent_id: str,
        objective: str,
        subtasks: Sequence[Subtask],
        mission_id: str | None = None,
    ) -> MissionPlan:
        plan = MissionPlan(
            mission_id=mission_id or str(uuid4()),
            root_agent_id=root_agent_id,
            objective=objective,
            subtasks={s.subtask_id: s for s in subtasks},
        )
        topological_order(plan)
        return plan


SubtaskExecutor = Callable[[Subtask, dict[str, Any]], Any]


class ExecutionCoordinator:
    """Coordinates subtask execution order, upstream result passing, and failure blocking."""

    def __init__(self, *, audit_trail: DecisionAuditTrail | None = None) -> None:
        self._audit = audit_trail if audit_trail is not None else DecisionAuditTrail()

    def run_plan(self, plan: MissionPlan, executor: SubtaskExecutor) -> MissionPlan:
        order = topological_order(plan)
        plan.status = "running"

        for subtask in order:
            failed_deps = [
                dep
                for dep in subtask.depends_on
                if plan.subtasks[dep].status in ("failed", "blocked", "cancelled")
            ]
            if failed_deps:
                subtask.status = "blocked"
                subtask.error = f"Blocked by failed dependencies: {', '.join(failed_deps)}"
                self._audit.record(
                    correlation_id=plan.mission_id,
                    actor_id=plan.root_agent_id,
                    target_agent_id=subtask.assigned_agent_id,
                    action=f"subtask.{subtask.subtask_id}",
                    outcome=AuditOutcome.DENIED,
                    reason=subtask.error,
                )
                continue

            upstream = {dep: plan.subtasks[dep].result for dep in subtask.depends_on}
            subtask.status = "running"
            try:
                subtask.result = executor(subtask, upstream)
                subtask.status = "succeeded"
                self._audit.record(
                    correlation_id=plan.mission_id,
                    actor_id=plan.root_agent_id,
                    target_agent_id=subtask.assigned_agent_id,
                    action=f"subtask.{subtask.subtask_id}",
                    outcome=AuditOutcome.ALLOWED,
                    reason="subtask succeeded",
                )
            except Exception as exc:
                subtask.status = "failed"
                subtask.error = str(redact(str(exc)))
                self._audit.record(
                    correlation_id=plan.mission_id,
                    actor_id=plan.root_agent_id,
                    target_agent_id=subtask.assigned_agent_id,
                    action=f"subtask.{subtask.subtask_id}",
                    outcome=AuditOutcome.FAILED,
                    reason=subtask.error,
                )

        if any(s.status in ("failed", "blocked") for s in plan.subtasks.values()):
            plan.status = "failed"
        else:
            plan.status = "succeeded"
        return plan
