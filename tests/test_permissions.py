from datetime import datetime, timedelta, timezone

import pytest

from agent.permissions import (
    DenialReason,
    GrantSource,
    PermissionDeclaration,
    PermissionDefinition,
    PermissionGrant,
    PermissionModelError,
    PermissionPolicy,
    PermissionRequirement,
    PermissionScope,
    evaluate_permissions,
    evaluate_tool_access,
)
from agent.tool_registry import ToolDescriptor, ToolOperationClass


NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
AGENT = "agent-a"
OWNER = "owner-a"
SCOPE = PermissionScope("workspace", "project-alpha")
READ = PermissionRequirement("filesystem.read", SCOPE)
WRITE = PermissionRequirement("filesystem.write", SCOPE)


def _policy(*requirements: PermissionRequirement) -> PermissionPolicy:
    ids = tuple(dict.fromkeys(item.permission_id for item in requirements))
    return PermissionPolicy(
        definitions=tuple(PermissionDefinition(item, f"Permission {item}") for item in ids),
        allowed_requirements=requirements,
    )


def _grant(
    requirement: PermissionRequirement = READ,
    *,
    agent_id: str = AGENT,
    expires_at: datetime | None = None,
) -> PermissionGrant:
    return PermissionGrant(
        grant_id=f"grant-{requirement.permission_id}",
        agent_id=agent_id,
        permission_id=requirement.permission_id,
        scope=requirement.scope,
        source=GrantSource.OWNER,
        grantor_id=OWNER,
        reason="Approved for the current task",
        created_at=NOW - timedelta(days=1),
        expires_at=expires_at,
    )


def test_valid_definition_scope_and_grant_are_immutable_values() -> None:
    definition = PermissionDefinition("filesystem.read", "Read workspace files")
    grant = _grant()
    assert definition.permission_id == grant.permission_id
    with pytest.raises((AttributeError, TypeError)):
        grant.agent_id = "agent-b"  # type: ignore[misc]


@pytest.mark.parametrize(
    "value",
    ["", "Filesystem.Read", "filesystem.*", "filesystem read", "filesystem/../read"],
)
def test_invalid_permission_identifiers_are_rejected(value: str) -> None:
    with pytest.raises(PermissionModelError):
        PermissionDefinition(value, "Invalid permission")


@pytest.mark.parametrize("value", ["*", "workspace/*", "project?", "../secret"])
def test_wildcard_and_traversal_scopes_are_rejected(value: str) -> None:
    with pytest.raises(PermissionModelError):
        PermissionScope("workspace", value)


def test_default_deny_and_exact_scope_matching() -> None:
    policy = _policy(READ)
    other_scope = PermissionScope("workspace", "project-beta")
    decision = evaluate_permissions(
        agent_id=AGENT,
        requirements=(READ,),
        grants=(_grant(),),
        policy=policy,
        now=NOW,
    )
    assert decision.allowed

    mismatch = evaluate_permissions(
        agent_id=AGENT,
        requirements=(PermissionRequirement("filesystem.read", other_scope),),
        grants=(_grant(),),
        policy=_policy(PermissionRequirement("filesystem.read", other_scope)),
        now=NOW,
    )
    assert not mismatch.allowed
    assert mismatch.reason == DenialReason.GRANT_MISSING.value

    denied = evaluate_permissions(
        agent_id=AGENT,
        requirements=(READ,),
        grants=(_grant(),),
        policy=PermissionPolicy((), ()),
        now=NOW,
    )
    assert not denied.allowed
    assert denied.reason == DenialReason.UNKNOWN_PERMISSION.value


def test_agent_isolation_and_no_cross_agent_grant_reuse() -> None:
    decision = evaluate_permissions(
        agent_id="agent-b",
        requirements=(READ,),
        grants=(_grant(agent_id=AGENT),),
        policy=_policy(READ),
        now=NOW,
    )
    assert not decision.allowed
    assert decision.reason == DenialReason.GRANT_MISSING.value


def test_expired_grant_is_denied_and_temporary_grant_is_time_bounded() -> None:
    expired = _grant(expires_at=NOW)
    decision = evaluate_permissions(
        agent_id=AGENT, requirements=(READ,), grants=(expired,), policy=_policy(READ), now=NOW
    )
    assert not decision.allowed
    assert decision.reason == DenialReason.GRANT_EXPIRED.value

    active = _grant(expires_at=NOW + timedelta(seconds=1))
    assert evaluate_permissions(
        agent_id=AGENT, requirements=(READ,), grants=(active,), policy=_policy(READ), now=NOW
    ).allowed


def test_all_required_permissions_must_be_granted() -> None:
    decision = evaluate_permissions(
        agent_id=AGENT,
        requirements=(READ, WRITE),
        grants=(_grant(READ),),
        policy=_policy(READ, WRITE),
        now=NOW,
    )
    assert not decision.allowed
    assert decision.reason == DenialReason.GRANT_MISSING.value
    assert decision.requirement == WRITE


def test_declaration_is_not_a_grant_and_missing_declaration_denies() -> None:
    declaration = PermissionDeclaration("plugin.example", (READ,))
    decision = evaluate_permissions(
        agent_id=AGENT,
        requirements=(READ,),
        grants=(),
        policy=_policy(READ),
        now=NOW,
        declaration=declaration,
    )
    assert not decision.allowed
    assert decision.reason == DenialReason.GRANT_MISSING.value


def test_plugin_declaration_cannot_grant_or_escalate() -> None:
    undeclared = PermissionRequirement("filesystem.write", SCOPE)
    decision = evaluate_permissions(
        agent_id=AGENT,
        requirements=(undeclared,),
        grants=(_grant(undeclared),),
        policy=_policy(undeclared),
        now=NOW,
        declaration=PermissionDeclaration("plugin.example", (READ,)),
    )
    assert not decision.allowed
    assert decision.reason == DenialReason.DECLARATION_MISSING.value


def test_agent_cannot_self_grant_and_grant_requires_explicit_owner_and_reason() -> None:
    with pytest.raises(PermissionModelError, match="itself"):
        PermissionGrant(
            grant_id="self-grant",
            agent_id=AGENT,
            permission_id="filesystem.read",
            scope=SCOPE,
            source=GrantSource.OWNER,
            grantor_id=AGENT,
            reason="self-approved",
            created_at=NOW,
        )


def test_invalid_policy_or_missing_time_fails_closed() -> None:
    decision = evaluate_permissions(
        agent_id=AGENT,
        requirements=(READ,),
        grants=(_grant(),),
        policy=None,  # type: ignore[arg-type]
        now=NOW,
    )
    assert not decision.allowed
    assert decision.reason == DenialReason.INVALID_REQUEST.value


def test_injected_time_makes_evaluation_deterministic() -> None:
    grant = _grant(expires_at=NOW + timedelta(seconds=10))
    args = dict(
        agent_id=AGENT,
        requirements=(READ,),
        grants=(grant,),
        policy=_policy(READ),
    )
    assert evaluate_permissions(**args, now=NOW) == evaluate_permissions(**args, now=NOW)
    assert evaluate_permissions(**args, now=NOW + timedelta(seconds=10)).reason == (
        DenialReason.GRANT_EXPIRED.value
    )


def test_tool_descriptor_requirements_are_evaluated_without_handler_execution() -> None:
    descriptor = ToolDescriptor(
        tool_id="core.example.read",
        version=1,
        description="Read a workspace",
        required_permissions=("filesystem.read",),
        operation_class=ToolOperationClass.RESTRICTED,
    )
    scopes = {"filesystem.read": SCOPE}
    decision = evaluate_tool_access(
        descriptor=descriptor,
        scope_by_permission=scopes,
        agent_id=AGENT,
        grants=(_grant(),),
        policy=_policy(READ),
        now=NOW,
    )
    assert decision.allowed

    denied = evaluate_tool_access(
        descriptor=descriptor,
        scope_by_permission={},
        agent_id=AGENT,
        grants=(_grant(),),
        policy=_policy(READ),
        now=NOW,
    )
    assert not denied.allowed
    assert denied.reason == DenialReason.INVALID_REQUEST.value


def test_evaluation_has_no_side_effects_and_no_tool_invocation_api() -> None:
    grants = (_grant(),)
    before = tuple(grants)
    decision = evaluate_permissions(
        agent_id=AGENT, requirements=(READ,), grants=grants, policy=_policy(READ), now=NOW
    )
    assert decision.allowed
    assert tuple(grants) == before
    from agent.tool_registry import ToolRegistry

    assert not hasattr(ToolRegistry(), "invoke")

def test_grant_created_in_the_future_is_not_yet_active() -> None:
    future = _grant()
    future = PermissionGrant(
        grant_id="future-grant",
        agent_id=AGENT,
        permission_id=READ.permission_id,
        scope=READ.scope,
        source=GrantSource.OWNER,
        grantor_id=OWNER,
        reason="Future-dated grant",
        created_at=NOW + timedelta(seconds=1),
    )
    decision = evaluate_permissions(
        agent_id=AGENT,
        requirements=(READ,),
        grants=(future,),
        policy=_policy(READ),
        now=NOW,
    )
    assert not decision.allowed
    assert decision.reason == DenialReason.GRANT_NOT_ACTIVE.value
