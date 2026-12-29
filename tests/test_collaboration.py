"""Tests for Phase 10 multi-agent messaging, delegation, planning, guardrails, and audit."""

from __future__ import annotations

import time
from typing import Any

import pytest

from agent.audit import AuditLog
from agent.collaboration import (
    AgentMember,
    AgentMessageBus,
    CoordinationCycleError,
    DecisionAuditTrail,
    DelegationDepthExceededError,
    DelegationGuardrails,
    DelegationLimitExceededError,
    DelegationLoopError,
    DelegationManager,
    DelegationRequest,
    DelegationTimeoutError,
    ExecutionCoordinator,
    GroupRegistry,
    MissionPlanner,
    Subtask,
    ready_subtasks,
    topological_order,
)

SECRET = "sk-collab-secret-555555"


def test_message_bus_delivery_and_secret_redaction() -> None:
    bus = AgentMessageBus()
    received: list[str] = []
    bus.subscribe("worker-a", lambda m: received.append(m.message_id))

    msg = bus.send(
        sender_id="planner",
        recipient_id="worker-a",
        kind="request",
        payload={"task": "analyze", "api_key": SECRET},
        correlation_id="corr-1",
    )
    assert received == [msg.message_id]
    assert SECRET not in str(msg.payload)

    inbox = bus.receive("worker-a")
    assert len(inbox) == 1
    assert inbox[0].message_id == msg.message_id
    assert bus.receive("worker-a") == []
    assert len(bus.history(correlation_id="corr-1")) == 1
    assert bus.history(correlation_id="other") == []


def test_group_registry_roles_and_capabilities() -> None:
    groups = GroupRegistry()
    groups.create_group(
        "research-team",
        "Research Team",
        members=[
            AgentMember("a-search", role="researcher", capabilities=frozenset({"web"}), priority=2),
            AgentMember(
                "a-lead", role="researcher", capabilities=frozenset({"web", "plan"}), priority=1
            ),
            AgentMember("a-write", role="writer", capabilities=frozenset({"draft"}), priority=1),
        ],
    )
    web_researchers = groups.find_members("research-team", role="researcher", capability="web")
    assert [m.agent_id for m in web_researchers] == ["a-lead", "a-search"]
    assert groups.remove_member("research-team", "a-write") is True
    assert groups.find_members("research-team", role="writer") == []


def test_delegation_guardrails_handoff_failure_and_audit_log() -> None:
    audit_log = AuditLog()
    trail = DecisionAuditTrail(audit_log=audit_log)
    bus = AgentMessageBus()
    manager = DelegationManager(
        bus=bus,
        guardrails=DelegationGuardrails(
            max_depth=2,
            max_delegations=2,
            max_duration_seconds=5.0,
        ),
        audit_trail=trail,
    )

    ok_res = manager.delegate(
        DelegationRequest(
            from_agent_id="lead",
            to_agent_id="specialist",
            task_payload={"query": "summarize"},
            correlation_id="m-1",
            depth=1,
            ancestors=("lead",),
        ),
        lambda req: {"summary": f"done:{req.task_payload['query']}"},
    )
    assert ok_res.ok is True
    assert ok_res.result == {"summary": "done:summarize"}

    # Failed remote agent returns structured redacted error result
    fail_res = manager.delegate(
        DelegationRequest(
            from_agent_id="lead",
            to_agent_id="flaky",
            task_payload={"query": "boom"},
            correlation_id="m-1",
            depth=1,
            ancestors=("lead",),
        ),
        lambda _: (_ for _ in ()).throw(RuntimeError(f"failed with token={SECRET}")),
    )
    assert fail_res.ok is False
    assert fail_res.error is not None and SECRET not in fail_res.error

    # Total delegation limit enforced
    with pytest.raises(DelegationLimitExceededError):
        manager.delegate(
            DelegationRequest(
                from_agent_id="lead",
                to_agent_id="other",
                task_payload={},
                correlation_id="m-1",
                depth=1,
                ancestors=("lead",),
            ),
            lambda _: "never",
        )

    # Self-delegation and loop detection
    with pytest.raises(DelegationLoopError):
        manager.delegate(
            DelegationRequest(
                from_agent_id="lead",
                to_agent_id="lead",
                task_payload={},
                correlation_id="m-loop",
                depth=1,
            ),
            lambda _: "never",
        )
    with pytest.raises(DelegationLoopError):
        manager.delegate(
            DelegationRequest(
                from_agent_id="worker",
                to_agent_id="lead",
                task_payload={},
                correlation_id="m-cycle",
                depth=2,
                ancestors=("lead", "worker"),
            ),
            lambda _: "never",
        )

    # Depth limit enforced
    with pytest.raises(DelegationDepthExceededError):
        manager.delegate(
            DelegationRequest(
                from_agent_id="worker",
                to_agent_id="sub",
                task_payload={},
                correlation_id="m-depth",
                depth=3,
                ancestors=("lead", "worker"),
            ),
            lambda _: "never",
        )

    # Timeout limit enforced
    with pytest.raises(DelegationTimeoutError):
        manager.delegate(
            DelegationRequest(
                from_agent_id="lead",
                to_agent_id="slow",
                task_payload={},
                correlation_id="m-timeout",
                depth=1,
                started_monotonic=time.monotonic() - 10.0,
            ),
            lambda _: "never",
        )

    chain = trail.get_chain("m-1")
    assert len(chain) == 3
    verification = audit_log.verify()
    assert verification.valid is True


def test_mission_planner_coordination_and_failure_blocking() -> None:
    planner = MissionPlanner()

    # Cycle must be rejected
    with pytest.raises(CoordinationCycleError):
        planner.create_plan(
            root_agent_id="lead",
            objective="cyclic",
            subtasks=[
                Subtask("s1", "First", depends_on=("s2",)),
                Subtask("s2", "Second", depends_on=("s1",)),
            ],
        )

    # Missing dependency must be rejected
    with pytest.raises(CoordinationCycleError):
        planner.create_plan(
            root_agent_id="lead",
            objective="missing dep",
            subtasks=[Subtask("s1", "First", depends_on=("ghost",))],
        )

    plan = planner.create_plan(
        root_agent_id="lead",
        objective="Research and report",
        subtasks=[
            Subtask("s1", "Gather", assigned_agent_id="researcher"),
            Subtask("s2", "Analyze", assigned_agent_id="analyst", depends_on=("s1",)),
            Subtask("s3", "Publish", assigned_agent_id="writer", depends_on=("s2",)),
        ],
    )
    assert [s.subtask_id for s in topological_order(plan)] == ["s1", "s2", "s3"]
    assert [s.subtask_id for s in ready_subtasks(plan)] == ["s1"]

    coordinator = ExecutionCoordinator()

    def _ok_exec(subtask: Subtask, upstream: dict[str, Any]) -> Any:
        if subtask.subtask_id == "s1":
            return {"facts": 3}
        if subtask.subtask_id == "s2":
            return {"score": upstream["s1"]["facts"] * 10}
        return {"report_score": upstream["s2"]["score"]}

    completed = coordinator.run_plan(plan, _ok_exec)
    assert completed.status == "succeeded"
    assert completed.subtasks["s3"].result == {"report_score": 30}

    # Upstream failure blocks downstream subtasks
    fail_plan = planner.create_plan(
        root_agent_id="lead",
        objective="Failure propagation",
        subtasks=[
            Subtask("s1", "Gather"),
            Subtask("s2", "Analyze", depends_on=("s1",)),
        ],
    )

    def _fail_exec(subtask: Subtask, _: dict[str, Any]) -> Any:
        if subtask.subtask_id == "s1":
            raise RuntimeError("network down")
        return "unreachable"

    failed = coordinator.run_plan(fail_plan, _fail_exec)
    assert failed.status == "failed"
    assert failed.subtasks["s1"].status == "failed"
    assert failed.subtasks["s2"].status == "blocked"
