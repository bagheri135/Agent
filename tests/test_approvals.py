import threading
from datetime import UTC, datetime, timedelta

import pytest

from agent.approvals import (
    ApprovalDecision,
    ApprovalError,
    ApprovalGate,
    ApprovalNotFoundError,
    ApprovalOutcome,
    ApprovalPolicy,
    ApprovalReason,
    ApprovalRecord,
    ApprovalRequest,
    ApprovalStateError,
    ApprovalStatus,
    compute_action_digest,
)
from agent.permissions import PermissionRequirement, PermissionScope
from agent.tool_registry import ToolOperationClass

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
AGENT = "agent-a"
HUMAN = "owner-a"
SCOPE = PermissionScope("workspace", "project-alpha")
WRITE = PermissionRequirement("filesystem.write", SCOPE)
DIGEST = compute_action_digest({"path": "notes.txt", "content": "hello"})


def _request(
    *,
    approval_id: str = "approval-1",
    agent_id: str = AGENT,
    tool_id: str = "core.filesystem.write",
    tool_version: int = 1,
    operation_class: ToolOperationClass = ToolOperationClass.HUMAN_APPROVED,
    requirements: tuple[PermissionRequirement, ...] = (WRITE,),
    action_digest: str = DIGEST,
    summary: str = "Write notes.txt in the workspace",
    requested_at: datetime = NOW,
    expires_at: datetime | None = None,
) -> ApprovalRequest:
    return ApprovalRequest(
        approval_id=approval_id,
        agent_id=agent_id,
        tool_id=tool_id,
        tool_version=tool_version,
        operation_class=operation_class,
        requirements=requirements,
        action_digest=action_digest,
        summary=summary,
        requested_at=requested_at,
        expires_at=expires_at if expires_at is not None else requested_at + timedelta(minutes=30),
    )


def _decision(
    *,
    approval_id: str = "approval-1",
    approver_id: str = HUMAN,
    approved: bool = True,
    decided_at: datetime = NOW + timedelta(minutes=1),
    reason: str = "Reviewed the exact action",
) -> ApprovalDecision:
    return ApprovalDecision(
        approval_id=approval_id,
        approver_id=approver_id,
        approved=approved,
        decided_at=decided_at,
        reason=reason,
    )


def _authorize(
    gate: ApprovalGate,
    *,
    agent_id: str = AGENT,
    tool_id: str = "core.filesystem.write",
    tool_version: int = 1,
    operation_class: ToolOperationClass = ToolOperationClass.HUMAN_APPROVED,
    requirements: tuple[PermissionRequirement, ...] = (WRITE,),
    action_digest: str = DIGEST,
    now: datetime = NOW + timedelta(minutes=2),
) -> ApprovalOutcome:
    return gate.authorize(
        agent_id=agent_id,
        tool_id=tool_id,
        tool_version=tool_version,
        operation_class=operation_class,
        requirements=requirements,
        action_digest=action_digest,
        now=now,
    )


# ---------------------------------------------------------------------------
# Value validation
# ---------------------------------------------------------------------------


def test_request_and_decision_are_immutable_values() -> None:
    request = _request()
    decision = _decision()
    assert request.approval_id == decision.approval_id
    with pytest.raises((AttributeError, TypeError)):
        request.agent_id = "agent-b"  # type: ignore[misc]
    with pytest.raises((AttributeError, TypeError)):
        decision.approved = False  # type: ignore[misc]


@pytest.mark.parametrize(
    "overrides",
    [
        {"approval_id": ""},
        {"approval_id": "has space"},
        {"agent_id": ""},
        {"agent_id": " agent-a"},
        {"tool_id": "filesystem.write"},
        {"tool_id": "core.Filesystem.Write"},
        {"tool_version": 0},
        {"tool_version": True},
        {"operation_class": ToolOperationClass.PROHIBITED},
        {"operation_class": ToolOperationClass.AUTOMATICALLY_PERMITTED},
        {"requirements": ()},
        {"requirements": (WRITE, WRITE)},
        {"action_digest": "not-a-digest"},
        {"action_digest": DIGEST.upper()},
        {"summary": ""},
        {"summary": "line\nbreak"},
        {"requested_at": datetime(2026, 12, 26, 12, 0)},
        {"expires_at": NOW},
        {"expires_at": NOW - timedelta(seconds=1)},
    ],
)
def test_request_rejects_invalid_values(overrides: dict[str, object]) -> None:
    with pytest.raises(ApprovalError):
        _request(**overrides)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "overrides",
    [
        {"approval_id": ""},
        {"approver_id": ""},
        {"approved": "yes"},
        {"decided_at": datetime(2026, 12, 26, 12, 0)},
        {"reason": ""},
    ],
)
def test_decision_rejects_invalid_values(overrides: dict[str, object]) -> None:
    with pytest.raises(ApprovalError):
        _decision(**overrides)  # type: ignore[arg-type]


def test_policy_defaults_and_validation() -> None:
    policy = ApprovalPolicy()
    assert policy.approval_required_classes == (ToolOperationClass.HUMAN_APPROVED,)
    assert policy.max_approval_lifetime_seconds == 3600
    with pytest.raises(ApprovalError):
        ApprovalPolicy(approval_required_classes=(ToolOperationClass.PROHIBITED,))
    with pytest.raises(ApprovalError):
        ApprovalPolicy(approval_required_classes=(ToolOperationClass.AUTOMATICALLY_PERMITTED,))
    with pytest.raises(ApprovalError):
        ApprovalPolicy(
            approval_required_classes=(
                ToolOperationClass.RESTRICTED,
                ToolOperationClass.RESTRICTED,
            )
        )
    with pytest.raises(ApprovalError):
        ApprovalPolicy(max_approval_lifetime_seconds=0)


def test_action_digest_is_canonical_and_rejects_non_json_input() -> None:
    first = compute_action_digest({"b": 1, "a": [1, 2]})
    second = compute_action_digest({"a": [1, 2], "b": 1})
    assert first == second
    assert len(first) == 64
    assert first != compute_action_digest({"a": [2, 1], "b": 1})
    with pytest.raises(ApprovalError):
        compute_action_digest({"value": object()})
    with pytest.raises(ApprovalError):
        compute_action_digest({"value": float("nan")})


def test_outcome_rejects_inconsistent_values() -> None:
    with pytest.raises(ApprovalError):
        ApprovalOutcome(True, ApprovalReason.APPROVAL_MISSING.value)
    with pytest.raises(ApprovalError):
        ApprovalOutcome(False, ApprovalReason.APPROVED.value)
    with pytest.raises(ApprovalError):
        ApprovalOutcome(False, ApprovalReason.NOT_REQUIRED.value)


# ---------------------------------------------------------------------------
# Request and decision lifecycle
# ---------------------------------------------------------------------------


def test_request_is_pending_and_listed_deterministically() -> None:
    gate = ApprovalGate()
    first = gate.request(_request(approval_id="approval-b"))
    second = gate.request(_request(approval_id="approval-a"))
    assert first.status is ApprovalStatus.PENDING
    assert second.status is ApprovalStatus.PENDING
    assert [record.request.approval_id for record in gate.pending()] == [
        "approval-a",
        "approval-b",
    ]
    assert gate.get("approval-a").status is ApprovalStatus.PENDING


def test_request_rejects_duplicate_identifier() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    with pytest.raises(ApprovalError):
        gate.request(_request())


def test_request_rejects_lifetime_beyond_policy() -> None:
    gate = ApprovalGate(ApprovalPolicy(max_approval_lifetime_seconds=60))
    with pytest.raises(ApprovalError):
        gate.request(_request(expires_at=NOW + timedelta(seconds=61)))


def test_unknown_approval_identifier_raises_not_found() -> None:
    gate = ApprovalGate()
    with pytest.raises(ApprovalNotFoundError):
        gate.get("approval-missing")
    with pytest.raises(ApprovalNotFoundError):
        gate.decide(_decision(approval_id="approval-missing"))


def test_agent_cannot_approve_its_own_operation() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    with pytest.raises(ApprovalError):
        gate.decide(_decision(approver_id=AGENT))
    assert gate.get("approval-1").status is ApprovalStatus.PENDING


def test_decision_cannot_precede_request() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    with pytest.raises(ApprovalError):
        gate.decide(_decision(decided_at=NOW - timedelta(seconds=1)))


def test_approved_decision_is_final_and_cannot_be_changed() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    record = gate.decide(_decision())
    assert record.status is ApprovalStatus.APPROVED
    assert record.decision is not None and record.decision.approved is True
    with pytest.raises(ApprovalStateError):
        gate.decide(_decision(approved=False))
    assert gate.get("approval-1").status is ApprovalStatus.APPROVED


def test_denied_decision_is_final() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    record = gate.decide(_decision(approved=False, reason="Too risky"))
    assert record.status is ApprovalStatus.DENIED
    with pytest.raises(ApprovalStateError):
        gate.decide(_decision(approved=True))
    outcome = _authorize(gate)
    assert outcome.allowed is False
    assert outcome.reason == ApprovalReason.APPROVAL_DENIED.value


def test_decision_after_expiry_marks_request_expired() -> None:
    gate = ApprovalGate()
    gate.request(_request(expires_at=NOW + timedelta(minutes=5)))
    with pytest.raises(ApprovalStateError):
        gate.decide(_decision(decided_at=NOW + timedelta(minutes=5)))
    assert gate.get("approval-1").status is ApprovalStatus.EXPIRED


def test_revoke_pending_or_approved_request() -> None:
    gate = ApprovalGate()
    gate.request(_request(approval_id="approval-pending"))
    revoked = gate.revoke(
        "approval-pending",
        revoked_at=NOW + timedelta(seconds=30),
        actor_id=HUMAN,
        reason="No longer needed",
    )
    assert revoked.status is ApprovalStatus.REVOKED
    with pytest.raises(ApprovalStateError):
        gate.revoke(
            "approval-pending",
            revoked_at=NOW + timedelta(seconds=40),
            actor_id=HUMAN,
            reason="Again",
        )

    gate.request(_request(approval_id="approval-approved"))
    gate.decide(_decision(approval_id="approval-approved"))
    revoked = gate.revoke(
        "approval-approved",
        revoked_at=NOW + timedelta(minutes=2),
        actor_id=HUMAN,
        reason="Circumstances changed",
    )
    assert revoked.status is ApprovalStatus.REVOKED
    outcome = _authorize(gate)
    assert outcome.allowed is False
    assert outcome.reason == ApprovalReason.APPROVAL_REVOKED.value


def test_revoke_rejects_invalid_arguments() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    with pytest.raises(ApprovalError):
        gate.revoke("approval-1", revoked_at=NOW - timedelta(seconds=1), actor_id=HUMAN, reason="x")
    with pytest.raises(ApprovalError):
        gate.revoke("approval-1", revoked_at=NOW, actor_id="", reason="x")
    with pytest.raises(ApprovalError):
        gate.revoke("approval-1", revoked_at=NOW, actor_id=HUMAN, reason="")
    with pytest.raises(ApprovalNotFoundError):
        gate.revoke("approval-missing", revoked_at=NOW, actor_id=HUMAN, reason="x")


# ---------------------------------------------------------------------------
# Authorization
# ---------------------------------------------------------------------------


def test_approved_operation_is_allowed_once_and_consumed() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    gate.decide(_decision())
    outcome = _authorize(gate)
    assert outcome.allowed is True
    assert outcome.reason == ApprovalReason.APPROVED.value
    assert outcome.approval_id == "approval-1"
    record = gate.get("approval-1")
    assert record.status is ApprovalStatus.CONSUMED
    assert record.consumed_at == NOW + timedelta(minutes=2)

    replay = _authorize(gate)
    assert replay.allowed is False
    assert replay.reason == ApprovalReason.APPROVAL_CONSUMED.value


def test_pending_approval_denies() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    outcome = _authorize(gate)
    assert outcome.allowed is False
    assert outcome.reason == ApprovalReason.APPROVAL_PENDING.value


def test_missing_approval_denies() -> None:
    gate = ApprovalGate()
    outcome = _authorize(gate)
    assert outcome.allowed is False
    assert outcome.reason == ApprovalReason.APPROVAL_MISSING.value


def test_expired_approval_denies_and_is_marked_expired() -> None:
    gate = ApprovalGate()
    gate.request(_request(expires_at=NOW + timedelta(minutes=5)))
    gate.decide(_decision())
    outcome = _authorize(gate, now=NOW + timedelta(minutes=5))
    assert outcome.allowed is False
    assert outcome.reason == ApprovalReason.APPROVAL_EXPIRED.value
    assert gate.get("approval-1").status is ApprovalStatus.EXPIRED


def test_expired_pending_request_denies_as_expired() -> None:
    gate = ApprovalGate()
    gate.request(_request(expires_at=NOW + timedelta(minutes=5)))
    outcome = _authorize(gate, now=NOW + timedelta(minutes=6))
    assert outcome.allowed is False
    assert outcome.reason == ApprovalReason.APPROVAL_EXPIRED.value
    assert gate.get("approval-1").status is ApprovalStatus.EXPIRED


def test_approval_is_bound_to_exact_operation() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    gate.decide(_decision())
    other_scope = PermissionRequirement("filesystem.write", PermissionScope("workspace", "other"))
    mismatches = [
        {"agent_id": "agent-b"},
        {"tool_id": "core.filesystem.delete"},
        {"tool_version": 2},
        {"requirements": (other_scope,)},
        {"action_digest": compute_action_digest({"path": "notes.txt", "content": "other"})},
    ]
    for mismatch in mismatches:
        outcome = _authorize(gate, **mismatch)  # type: ignore[arg-type]
        assert outcome.allowed is False, mismatch
        assert outcome.reason == ApprovalReason.APPROVAL_MISSING.value
    assert gate.get("approval-1").status is ApprovalStatus.APPROVED
    assert _authorize(gate).allowed is True


def test_prohibited_operation_is_never_allowed() -> None:
    gate = ApprovalGate(
        ApprovalPolicy(
            approval_required_classes=(
                ToolOperationClass.RESTRICTED,
                ToolOperationClass.HUMAN_APPROVED,
            )
        )
    )
    outcome = _authorize(gate, operation_class=ToolOperationClass.PROHIBITED)
    assert outcome.allowed is False
    assert outcome.reason == ApprovalReason.PROHIBITED.value


def test_automatically_permitted_operation_needs_no_approval() -> None:
    gate = ApprovalGate()
    outcome = _authorize(gate, operation_class=ToolOperationClass.AUTOMATICALLY_PERMITTED)
    assert outcome.allowed is True
    assert outcome.reason == ApprovalReason.NOT_REQUIRED.value
    assert outcome.approval_id is None


def test_restricted_operation_requires_approval_only_when_policy_says_so() -> None:
    default_gate = ApprovalGate()
    outcome = _authorize(default_gate, operation_class=ToolOperationClass.RESTRICTED)
    assert outcome.allowed is True
    assert outcome.reason == ApprovalReason.NOT_REQUIRED.value

    strict_gate = ApprovalGate(
        ApprovalPolicy(
            approval_required_classes=(
                ToolOperationClass.RESTRICTED,
                ToolOperationClass.HUMAN_APPROVED,
            )
        )
    )
    denied = _authorize(strict_gate, operation_class=ToolOperationClass.RESTRICTED)
    assert denied.allowed is False
    assert denied.reason == ApprovalReason.APPROVAL_MISSING.value

    strict_gate.request(_request(operation_class=ToolOperationClass.RESTRICTED))
    strict_gate.decide(_decision())
    allowed = _authorize(strict_gate, operation_class=ToolOperationClass.RESTRICTED)
    assert allowed.allowed is True
    assert allowed.reason == ApprovalReason.APPROVED.value


def test_malformed_authorization_input_fails_closed() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    gate.decide(_decision())
    malformed = [
        {"agent_id": ""},
        {"tool_id": "not-core"},
        {"tool_version": 0},
        {"operation_class": "human_approved"},
        {"requirements": ()},
        {"requirements": (WRITE, WRITE)},
        {"action_digest": "bad"},
        {"now": datetime(2026, 12, 26, 12, 0)},
    ]
    for overrides in malformed:
        outcome = _authorize(gate, **overrides)  # type: ignore[arg-type]
        assert outcome.allowed is False, overrides
        assert outcome.reason == ApprovalReason.INVALID_REQUEST.value
    assert gate.get("approval-1").status is ApprovalStatus.APPROVED


def test_earliest_valid_approval_is_consumed_first() -> None:
    gate = ApprovalGate()
    gate.request(_request(approval_id="approval-late", requested_at=NOW + timedelta(minutes=1)))
    gate.decide(_decision(approval_id="approval-late", decided_at=NOW + timedelta(minutes=2)))
    gate.request(_request(approval_id="approval-early", requested_at=NOW))
    gate.decide(_decision(approval_id="approval-early", decided_at=NOW + timedelta(minutes=1)))

    first = _authorize(gate, now=NOW + timedelta(minutes=3))
    assert first.allowed is True
    assert first.approval_id == "approval-early"
    second = _authorize(gate, now=NOW + timedelta(minutes=3))
    assert second.allowed is True
    assert second.approval_id == "approval-late"
    third = _authorize(gate, now=NOW + timedelta(minutes=3))
    assert third.allowed is False
    assert third.reason == ApprovalReason.APPROVAL_CONSUMED.value


def test_approval_is_not_consumed_when_decision_is_in_the_future() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    gate.decide(_decision(decided_at=NOW + timedelta(minutes=10)))
    outcome = _authorize(gate, now=NOW + timedelta(minutes=5))
    assert outcome.allowed is False
    assert outcome.reason == ApprovalReason.APPROVAL_PENDING.value
    assert gate.get("approval-1").status is ApprovalStatus.APPROVED
    later = _authorize(gate, now=NOW + timedelta(minutes=11))
    assert later.allowed is True


def test_concurrent_authorization_consumes_approval_exactly_once() -> None:
    gate = ApprovalGate()
    gate.request(_request())
    gate.decide(_decision())
    outcomes: list[ApprovalOutcome] = []
    lock = threading.Lock()
    barrier = threading.Barrier(8)

    def worker() -> None:
        barrier.wait()
        outcome = _authorize(gate)
        with lock:
            outcomes.append(outcome)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    allowed = [outcome for outcome in outcomes if outcome.allowed]
    assert len(allowed) == 1
    assert all(
        outcome.reason == ApprovalReason.APPROVAL_CONSUMED.value
        for outcome in outcomes
        if not outcome.allowed
    )


def test_gate_rejects_invalid_policy_and_request_types() -> None:
    with pytest.raises(ApprovalError):
        ApprovalGate("policy")  # type: ignore[arg-type]
    gate = ApprovalGate()
    with pytest.raises(ApprovalError):
        gate.request("request")  # type: ignore[arg-type]
    with pytest.raises(ApprovalError):
        gate.decide("decision")  # type: ignore[arg-type]
    with pytest.raises(ApprovalError):
        gate.get("")
    assert isinstance(gate.pending(), tuple)
    assert isinstance(gate.get.__doc__, str)
    assert isinstance(ApprovalRecord.__dataclass_fields__, dict)
