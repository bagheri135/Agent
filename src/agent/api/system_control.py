"""Management API for the Phase 03 windows-control plugin."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from agent.api.auth import SCOPE_ADMIN, ApiPrincipal, require_scope
from agent.api.errors import ApiError
from agent.audit import AuditLog
from agent.windows_control import (
    AppNotAllowedError,
    PendingPowerApproval,
    PowerAction,
    SystemPermissionDeniedError,
    WindowsControlError,
    WindowsControlPlugin,
    WindowsControlService,
)

router = APIRouter(prefix="/api/v1/system", tags=["system"])

AdminDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_ADMIN))]


def _get_service(request: Request) -> WindowsControlService:
    svc = getattr(request.app.state, "windows_control_service", None)
    if not isinstance(svc, WindowsControlService):
        svc = WindowsControlService()
        request.app.state.windows_control_service = svc
    return svc


def _get_audit(request: Request) -> AuditLog | None:
    return getattr(request.app.state, "audit_log", None)


class PermissionUpdateRequest(BaseModel):
    enabled: bool


class VolumeRequest(BaseModel):
    action: Literal["set", "adjust", "mute", "unmute"]
    value: int | None = Field(default=None, ge=-100, le=100)


class LaunchAppRequest(BaseModel):
    app_id: str = Field(..., min_length=1, max_length=64)


class ProposePowerRequest(BaseModel):
    action: PowerAction


class PowerApprovalResponse(BaseModel):
    approval_id: str
    action: PowerAction
    requested_by: str
    status: Literal["pending", "approved", "rejected"]
    created_at: datetime
    decided_at: datetime | None = None
    result: dict[str, Any] = {}


def _serialize_power_approval(item: PendingPowerApproval) -> PowerApprovalResponse:
    return PowerApprovalResponse(
        approval_id=item.approval_id,
        action=item.action,
        requested_by=item.requested_by,
        status=item.status,
        created_at=item.created_at,
        decided_at=item.decided_at,
        result=dict(item.result),
    )


@router.get("/status")
def system_status(request: Request, principal: AdminDep) -> dict[str, Any]:
    """Return windows-control plugin manifest summary, permissions, apps, and approvals."""
    _ = principal
    svc = _get_service(request)
    plugin = WindowsControlPlugin(service=svc)
    m = plugin.manifest
    return {
        "plugin": {
            "plugin_id": m.plugin_id,
            "name": m.name,
            "version": m.version,
            "extension_types": list(m.extension_types),
            "requested_permissions": sorted(m.requested_permissions),
        },
        "permissions": svc.get_permissions(),
        "apps": svc.list_apps(),
        "power_approvals": [
            _serialize_power_approval(x).model_dump(mode="json")
            for x in svc.list_power_approvals()
        ],
    }


@router.put("/permissions/{perm}")
def update_permission(
    perm: str,
    payload: PermissionUpdateRequest,
    request: Request,
    principal: AdminDep,
) -> dict[str, Any]:
    svc = _get_service(request)
    try:
        perms = svc.set_permission(
            perm,
            payload.enabled,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except WindowsControlError as exc:
        raise ApiError(status_code=400, code="invalid_permission", message=str(exc)) from None
    return {"permissions": perms}


@router.post("/volume")
def control_volume(
    payload: VolumeRequest,
    request: Request,
    principal: AdminDep,
) -> dict[str, Any]:
    svc = _get_service(request)
    try:
        return svc.volume(
            action=payload.action,
            value=payload.value,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except SystemPermissionDeniedError as exc:
        raise ApiError(status_code=403, code="permission_denied", message=str(exc)) from None
    except WindowsControlError as exc:
        raise ApiError(status_code=400, code="validation_error", message=str(exc)) from None


@router.post("/apps/launch")
def launch_app(
    payload: LaunchAppRequest,
    request: Request,
    principal: AdminDep,
) -> dict[str, Any]:
    svc = _get_service(request)
    try:
        return svc.launch_app(
            payload.app_id,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except SystemPermissionDeniedError as exc:
        raise ApiError(status_code=403, code="permission_denied", message=str(exc)) from None
    except AppNotAllowedError as exc:
        raise ApiError(status_code=403, code="app_not_allowed", message=str(exc)) from None


@router.get("/power/approvals")
def list_power_approvals(request: Request, principal: AdminDep) -> dict[str, Any]:
    _ = principal
    svc = _get_service(request)
    items = [_serialize_power_approval(x) for x in svc.list_power_approvals()]
    return {"items": items, "total": len(items)}


@router.post(
    "/power/propose",
    response_model=PowerApprovalResponse,
    status_code=status.HTTP_201_CREATED,
)
def propose_power(
    payload: ProposePowerRequest,
    request: Request,
    principal: AdminDep,
) -> PowerApprovalResponse:
    svc = _get_service(request)
    try:
        item = svc.propose_power_action(
            payload.action,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except SystemPermissionDeniedError as exc:
        raise ApiError(status_code=403, code="permission_denied", message=str(exc)) from None
    except WindowsControlError as exc:
        raise ApiError(status_code=400, code="validation_error", message=str(exc)) from None
    return _serialize_power_approval(item)


@router.post("/power/approvals/{approval_id}/approve", response_model=PowerApprovalResponse)
def approve_power(
    approval_id: str,
    request: Request,
    principal: AdminDep,
) -> PowerApprovalResponse:
    svc = _get_service(request)
    try:
        item = svc.approve_power_action(
            approval_id,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except KeyError:
        raise ApiError(status_code=404, code="not_found", message="Approval not found.") from None
    except SystemPermissionDeniedError as exc:
        raise ApiError(status_code=403, code="permission_denied", message=str(exc)) from None
    except WindowsControlError as exc:
        raise ApiError(status_code=409, code="approval_conflict", message=str(exc)) from None
    return _serialize_power_approval(item)


@router.post("/power/approvals/{approval_id}/reject", response_model=PowerApprovalResponse)
def reject_power(
    approval_id: str,
    request: Request,
    principal: AdminDep,
) -> PowerApprovalResponse:
    svc = _get_service(request)
    try:
        item = svc.reject_power_action(
            approval_id,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except KeyError:
        raise ApiError(status_code=404, code="not_found", message="Approval not found.") from None
    except WindowsControlError as exc:
        raise ApiError(status_code=409, code="approval_conflict", message=str(exc)) from None
    return _serialize_power_approval(item)
