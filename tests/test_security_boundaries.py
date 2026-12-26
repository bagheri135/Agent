"""Cross-boundary security tests.

Each security boundary in the project must fail closed on its own and must be
recordable in the audit log without leaking secrets. These tests exercise the
permission, approval, filesystem, network, sandbox, secret and audit boundaries
together and assert that every denial is structured, stable and auditable.
"""

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agent.approvals import (
    ApprovalDecision,
    ApprovalError,
    ApprovalGate,
    ApprovalReason,
    ApprovalRequest,
    compute_action_digest,
)
from agent.audit import AuditError, AuditEventType, AuditLog, AuditOutcome, load_jsonl
from agent.filesystem import (
    FILESYSTEM_READ,
    FILESYSTEM_SCOPE_KIND,
    FilesystemAuthorizationError,
    FilesystemGateway,
    FilesystemPathError,
    FilesystemRoot,
)
from agent.network import (
    NETWORK_CONNECT,
    NETWORK_SCOPE_KIND,
    NetworkAuthorizationError,
    NetworkDestination,
    NetworkDestinationError,
    NetworkGateway,
)
from agent.permissions import (
    DenialReason,
    GrantSource,
    PermissionDefinition,
    PermissionGrant,
    PermissionPolicy,
    PermissionRequirement,
    PermissionScope,
    evaluate_permissions,
)
from agent.sandbox import (
    SandboxBackend,
    SandboxConfigurationError,
    SandboxIsolationError,
    SandboxPolicy,
    SandboxRequest,
    SandboxRunner,
)
from agent.secrets import (
    REDACTED,
    SecretRedactionFilter,
    SensitiveDataError,
    clear_known_secrets,
    redact,
    register_known_secret,
)
from agent.tool_registry import (
    ToolDescriptor,
    ToolNotRegisteredError,
    ToolOperationClass,
    ToolRegistrationError,
    ToolRegistry,
)

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
AGENT = "agent-a"
OWNER = "owner-a"
WORKSPACE = PermissionScope("workspace", "project-alpha")
READ = PermissionRequirement("filesystem.read", WORKSPACE)
SECRET_VALUE = "boundary-secret-value-123456"


@pytest.fixture(autouse=True)
def _clear_secrets() -> None:
    clear_known_secrets()


def _policy(*requirements: PermissionRequirement) -> PermissionPolicy:
    ids = tuple(dict.fromkeys(item.permission_id for item in requirements))
    return PermissionPolicy(
        definitions=tuple(PermissionDefinition(item, f"Permission {item}") for item in ids),
        allowed_requirements=requirements,
    )


def _grant(requirement: PermissionRequirement, *, agent_id: str = AGENT) -> PermissionGrant:
    return PermissionGrant(
        grant_id=f"grant-{requirement.permission_id}-{requirement.scope.value}",
        agent_id=agent_id,
        permission_id=requirement.permission_id,
        scope=requirement.scope,
        source=GrantSource.OWNER,
        grantor_id=OWNER,
        reason="Boundary test grant",
        created_at=NOW - timedelta(hours=1),
    )


def _runtime_root(tmp_path: Path) -> Path:
    root = tmp_path / "rootfs"
    for name in ("proc", "dev", "tmp", "work"):
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


class _FailingBackend(SandboxBackend):
    """Test-only backend that fails isolation verification."""

    @property
    def name(self) -> str:
        return "failing"

    def verify(self, policy: SandboxPolicy) -> None:
        raise SandboxIsolationError("sandbox isolation could not be established")

    def build_argv(
        self,
        policy: SandboxPolicy,
        request: SandboxRequest,
        input_directory: Path | None,
        runtime_root_fd: int | None = None,
    ) -> tuple[str, ...]:
        raise AssertionError("build_argv must not be called when verification fails")


# ---------------------------------------------------------------------------
# Permission boundary
# ---------------------------------------------------------------------------


def test_permission_boundary_denies_without_grant_and_audits() -> None:
    log = AuditLog()
    decision = evaluate_permissions(
        agent_id=AGENT,
        requirements=(READ,),
        grants=(),
        policy=_policy(READ),
        now=NOW,
    )
    assert decision.allowed is False
    assert decision.reason == DenialReason.GRANT_MISSING.value
    event = log.append(
        event_type=AuditEventType.PERMISSION_DENIAL,
        occurred_at=NOW,
        actor_id=AGENT,
        action=READ.permission_id,
        outcome=AuditOutcome.DENIED,
        reason=decision.reason,
        agent_id=AGENT,
        resource=READ.scope.value,
    )
    assert event.outcome is AuditOutcome.DENIED
    assert event.reason == "grant_missing"
    assert log.verify().valid is True


def test_permission_boundary_denies_malformed_input() -> None:
    decision = evaluate_permissions(
        agent_id="",
        requirements=(),
        grants=(),
        policy=_policy(READ),
        now=NOW,
    )
    assert decision.allowed is False
    assert decision.reason == DenialReason.INVALID_REQUEST.value


# ---------------------------------------------------------------------------
# Approval boundary
# ---------------------------------------------------------------------------


def test_approval_boundary_denies_without_approval_and_audits() -> None:
    log = AuditLog()
    gate = ApprovalGate()
    digest = compute_action_digest({"path": "notes.txt"})
    outcome = gate.authorize(
        agent_id=AGENT,
        tool_id="core.filesystem.write",
        tool_version=1,
        operation_class=ToolOperationClass.HUMAN_APPROVED,
        requirements=(READ,),
        action_digest=digest,
        now=NOW,
    )
    assert outcome.allowed is False
    assert outcome.reason == ApprovalReason.APPROVAL_MISSING.value
    event = log.append(
        event_type=AuditEventType.APPROVAL_OUTCOME,
        occurred_at=NOW,
        actor_id=AGENT,
        action="core.filesystem.write",
        outcome=AuditOutcome.DENIED,
        reason=outcome.reason,
        agent_id=AGENT,
        details={"tool_version": 1, "action_digest": digest},
    )
    assert event.detail("action_digest") == digest
    assert log.verify().valid is True


def test_approval_boundary_denies_prohibited_operations() -> None:
    gate = ApprovalGate()
    outcome = gate.authorize(
        agent_id=AGENT,
        tool_id="core.filesystem.write",
        tool_version=1,
        operation_class=ToolOperationClass.PROHIBITED,
        requirements=(READ,),
        action_digest=compute_action_digest({"path": "notes.txt"}),
        now=NOW,
    )
    assert outcome.allowed is False
    assert outcome.reason == ApprovalReason.PROHIBITED.value


def test_approval_boundary_rejects_self_approval_and_audits_violation() -> None:
    log = AuditLog()
    gate = ApprovalGate()
    request = ApprovalRequest(
        approval_id="approval-1",
        agent_id=AGENT,
        tool_id="core.filesystem.write",
        tool_version=1,
        operation_class=ToolOperationClass.HUMAN_APPROVED,
        requirements=(READ,),
        action_digest=compute_action_digest({"path": "notes.txt"}),
        summary="Write notes.txt",
        requested_at=NOW,
        expires_at=NOW + timedelta(minutes=10),
    )
    gate.request(request)
    with pytest.raises(ApprovalError):
        gate.decide(
            ApprovalDecision(
                approval_id="approval-1",
                approver_id=AGENT,
                approved=True,
                decided_at=NOW + timedelta(seconds=1),
                reason="Self approval attempt",
            )
        )
    event = log.append(
        event_type=AuditEventType.SECURITY_VIOLATION,
        occurred_at=NOW + timedelta(seconds=1),
        actor_id=AGENT,
        action="approval.decide",
        outcome=AuditOutcome.DENIED,
        reason="self_approval_rejected",
        agent_id=AGENT,
        resource="approval-1",
    )
    assert event.event_type is AuditEventType.SECURITY_VIOLATION
    assert gate.get("approval-1").status.value == "pending"


# ---------------------------------------------------------------------------
# Filesystem boundary
# ---------------------------------------------------------------------------


def test_filesystem_boundary_denies_unauthorized_and_traversal(tmp_path: Path) -> None:
    log = AuditLog()
    root = FilesystemRoot("workspace", tmp_path)
    requirement = PermissionRequirement(
        FILESYSTEM_READ, PermissionScope(FILESYSTEM_SCOPE_KIND, "workspace")
    )
    (tmp_path / "notes.txt").write_text("hello", encoding="utf-8")

    unauthorized = FilesystemGateway([root], policy=_policy(requirement), grants=())
    with pytest.raises(FilesystemAuthorizationError):
        unauthorized.read_file(AGENT, "workspace", "notes.txt")
    log.append(
        event_type=AuditEventType.FILESYSTEM_ACCESS,
        occurred_at=NOW,
        actor_id=AGENT,
        action="filesystem.read",
        outcome=AuditOutcome.DENIED,
        reason="not_authorized",
        agent_id=AGENT,
        resource="workspace",
    )

    authorized = FilesystemGateway(
        [root], policy=_policy(requirement), grants=(_grant(requirement),)
    )
    with pytest.raises(FilesystemPathError):
        authorized.read_file(AGENT, "workspace", "../escape.txt")
    log.append(
        event_type=AuditEventType.FILESYSTEM_ACCESS,
        occurred_at=NOW,
        actor_id=AGENT,
        action="filesystem.read",
        outcome=AuditOutcome.DENIED,
        reason="path_rejected",
        agent_id=AGENT,
        resource="workspace",
    )
    assert log.verify().valid is True
    assert [event.outcome for event in log.events()] == [AuditOutcome.DENIED, AuditOutcome.DENIED]


# ---------------------------------------------------------------------------
# Network boundary
# ---------------------------------------------------------------------------


def test_network_boundary_denies_unlisted_destination_and_missing_grant() -> None:
    log = AuditLog()
    destination = NetworkDestination(hostname="api.example.test", port=443)
    requirement = PermissionRequirement(
        NETWORK_CONNECT, PermissionScope(NETWORK_SCOPE_KIND, destination.origin)
    )
    resolved: list[tuple[str, int]] = []

    def resolver(hostname: str, port: int) -> tuple[str, ...]:
        resolved.append((hostname, port))
        return ("93.184.216.34",)

    gateway = NetworkGateway(
        [destination],
        policy=_policy(requirement),
        grants=(),
        resolver=resolver,
        clock=lambda: NOW,
    )
    with pytest.raises(NetworkDestinationError):
        gateway.authorize_url(AGENT, "https://evil.example.test/")
    with pytest.raises(NetworkAuthorizationError):
        gateway.authorize_url(AGENT, "https://api.example.test/v1/items")
    assert resolved == []
    log.append(
        event_type=AuditEventType.NETWORK_ACCESS,
        occurred_at=NOW,
        actor_id=AGENT,
        action="network.connect",
        outcome=AuditOutcome.DENIED,
        reason="not_authorized",
        agent_id=AGENT,
        resource=destination.origin,
    )
    assert log.verify().valid is True


# ---------------------------------------------------------------------------
# Sandbox boundary
# ---------------------------------------------------------------------------


def test_sandbox_boundary_rejects_untrusted_runtime_root() -> None:
    host_root = Path(Path.cwd().anchor)
    with pytest.raises(SandboxConfigurationError):
        SandboxPolicy(runtime_root=host_root)


def test_sandbox_boundary_fails_closed_when_backend_verification_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = AuditLog()
    policy = SandboxPolicy(runtime_root=_runtime_root(tmp_path))

    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("no process may be started when isolation fails")

    monkeypatch.setattr("agent.sandbox.subprocess.Popen", fail)
    runner = SandboxRunner(policy, backend=_FailingBackend())
    with pytest.raises(SandboxIsolationError):
        runner.run(SandboxRequest(command="/bin/sh"))
    log.append(
        event_type=AuditEventType.SANDBOX_EXECUTION,
        occurred_at=NOW,
        actor_id=AGENT,
        action="sandbox.run",
        outcome=AuditOutcome.DENIED,
        reason="isolation_failed",
        agent_id=AGENT,
    )
    assert log.verify().valid is True


# ---------------------------------------------------------------------------
# Secret and audit boundaries
# ---------------------------------------------------------------------------


def test_secret_boundary_redacts_and_strict_mode_rejects() -> None:
    register_known_secret(SECRET_VALUE)
    redacted = redact({"token": SECRET_VALUE, "note": f"value is {SECRET_VALUE}"})
    assert isinstance(redacted, dict)
    assert redacted["token"] == REDACTED
    assert SECRET_VALUE not in redacted["note"]
    with pytest.raises(SensitiveDataError):
        redact({"note": f"value is {SECRET_VALUE}"}, strict=True)


def test_secret_boundary_redacts_log_records() -> None:
    register_known_secret(SECRET_VALUE)
    record = logging.LogRecord(
        name="agent.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="using token %s",
        args=(SECRET_VALUE,),
        exc_info=None,
    )
    SecretRedactionFilter(known_secrets=(SECRET_VALUE,)).filter(record)
    assert SECRET_VALUE not in record.getMessage()


def test_audit_boundary_redacts_and_detects_tampering() -> None:
    register_known_secret(SECRET_VALUE)
    log = AuditLog()
    event = log.append(
        event_type=AuditEventType.SECRET_ACCESS,
        occurred_at=NOW,
        actor_id=AGENT,
        action="secret.read",
        outcome=AuditOutcome.DENIED,
        reason=f"denied for {SECRET_VALUE}",
        agent_id=AGENT,
        details={"token": SECRET_VALUE},
    )
    assert SECRET_VALUE not in event.reason
    assert event.detail("token") == REDACTED
    exported = log.to_jsonl()
    assert SECRET_VALUE not in exported
    assert load_jsonl(exported) == log.events()
    tampered = exported.replace("secret.read", "secret.write")
    with pytest.raises(AuditError):
        load_jsonl(tampered)


def test_all_boundary_denials_form_one_verifiable_chain() -> None:
    register_known_secret(SECRET_VALUE)
    log = AuditLog()
    for index, event_type in enumerate(
        (
            AuditEventType.PERMISSION_DENIAL,
            AuditEventType.APPROVAL_OUTCOME,
            AuditEventType.FILESYSTEM_ACCESS,
            AuditEventType.NETWORK_ACCESS,
            AuditEventType.SANDBOX_EXECUTION,
            AuditEventType.SECURITY_VIOLATION,
        ),
        start=1,
    ):
        log.append(
            event_type=event_type,
            occurred_at=NOW + timedelta(seconds=index),
            actor_id=AGENT,
            action=f"boundary.{index}",
            outcome=AuditOutcome.DENIED,
            reason=f"denied {SECRET_VALUE}",
            agent_id=AGENT,
            details={"attempt": index},
        )
    events = log.events()
    assert len(events) == 6
    assert all(event.outcome is AuditOutcome.DENIED for event in events)
    assert all(SECRET_VALUE not in event.reason for event in events)
    assert log.verify().valid is True
    assert load_jsonl(log.to_jsonl()) == events


# ---------------------------------------------------------------------------
# Tool registry boundary
# ---------------------------------------------------------------------------


class _Handler:
    def validate_input(self, input_document: object) -> None:
        return None

    def execute(self, input_document: object) -> object:
        return input_document


def test_tool_registry_boundary_exposes_metadata_only() -> None:
    registry = ToolRegistry()
    descriptor = ToolDescriptor(
        tool_id="core.filesystem.write",
        version=1,
        description="Write a file",
        required_permissions=("filesystem.write",),
        operation_class=ToolOperationClass.HUMAN_APPROVED,
    )
    registry.register(descriptor, _Handler())
    resolved = registry.resolve("core.filesystem.write", 1)
    assert resolved == descriptor
    assert not hasattr(resolved, "execute")
    assert not hasattr(registry, "invoke")
    with pytest.raises(ToolNotRegisteredError):
        registry.resolve("core.filesystem.write", 2)
    with pytest.raises(ToolRegistrationError):
        registry.register(
            ToolDescriptor(
                tool_id="core.filesystem.delete",
                version=1,
                description="Delete a file",
                required_permissions=("filesystem.delete",),
                operation_class=ToolOperationClass.PROHIBITED,
            ),
            _Handler(),
        )
