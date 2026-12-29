"""Management API for Phase 04 Desktop & Media Automation."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agent.api.auth import SCOPE_ADMIN, ApiPrincipal, require_scope
from agent.api.deps import get_session
from agent.api.errors import ApiError
from agent.audit import AuditEventType, AuditLog, AuditOutcome
from agent.db.models import Workspace
from agent.media_automation import (
    MediaAutomationError,
    OutputFormat,
    PhotoshopScriptSpec,
    PillowBatchOptions,
    check_media_capabilities,
    generate_photoshop_jsx,
    process_image_batch,
)
from agent.workspace_tools import WorkspacePathDeniedError, WorkspaceToolError

router = APIRouter(prefix="/api/v1/media", tags=["media"])

SessionDep = Annotated[Session, Depends(get_session)]
AdminDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_ADMIN))]


def _audit(
    request: Request,
    *,
    actor_id: str,
    action: str,
    outcome: AuditOutcome,
    resource: str,
    reason: str,
) -> None:
    audit_log: AuditLog | None = getattr(request.app.state, "audit_log", None)
    if audit_log is None:
        return
    try:
        audit_log.append(
            event_type=AuditEventType.TOOL_INVOCATION,
            occurred_at=datetime.now(UTC),
            actor_id=actor_id,
            action=action,
            outcome=outcome,
            resource=resource,
            reason=reason or action,
        )
    except Exception:
        return


def _get_workspace(session: Session, workspace_id: str) -> Workspace:
    row = session.get(Workspace, workspace_id)
    if row is None:
        raise ApiError(
            status_code=404,
            code="not_found",
            message=f"Workspace '{workspace_id}' was not found.",
        )
    return row


class PillowBatchRequest(BaseModel):
    workspace_id: str = Field(..., min_length=1)
    input_paths: list[str] = Field(..., min_length=1, max_length=50)
    output_dir: str = Field(default="output", max_length=200)
    width: int | None = Field(default=None, ge=1, le=8192)
    height: int | None = Field(default=None, ge=1, le=8192)
    brightness: float = Field(default=1.0, ge=0.1, le=3.0)
    contrast: float = Field(default=1.0, ge=0.1, le=3.0)
    watermark_text: str | None = Field(default=None, max_length=80)
    output_format: OutputFormat | None = None


class PhotoshopJsxRequest(BaseModel):
    workspace_id: str = Field(..., min_length=1)
    source_path: str = Field(..., min_length=1, max_length=500)
    output_dir: str = Field(default="output", max_length=200)
    output_format: OutputFormat = "PNG"
    action_name: str | None = Field(default=None, max_length=120)
    action_set: str | None = Field(default=None, max_length=120)
    text_layer_name: str | None = Field(default=None, max_length=120)
    text_layer_value: str | None = Field(default=None, max_length=500)
    brightness: int | None = Field(default=None, ge=-150, le=150)
    contrast: int | None = Field(default=None, ge=-50, le=100)
    execute: bool = False


@router.get("/status")
def media_status(principal: AdminDep) -> dict[str, Any]:
    """Report optional media backend availability (Pillow and Photoshop COM)."""
    _ = principal
    return {"capabilities": check_media_capabilities()}


@router.post("/pillow/batch")
def pillow_batch(
    payload: PillowBatchRequest,
    request: Request,
    session: SessionDep,
    principal: AdminDep,
) -> dict[str, Any]:
    ws = _get_workspace(session, payload.workspace_id)
    try:
        items = process_image_batch(
            Path(ws.root_path),
            payload.input_paths,
            PillowBatchOptions(
                width=payload.width,
                height=payload.height,
                brightness=payload.brightness,
                contrast=payload.contrast,
                watermark_text=payload.watermark_text,
                output_format=payload.output_format,
                output_dir=payload.output_dir,
            ),
        )
    except WorkspacePathDeniedError as exc:
        _audit(
            request,
            actor_id=principal.actor_id,
            action="media.pillow.batch",
            outcome=AuditOutcome.DENIED,
            resource=ws.name,
            reason=str(exc),
        )
        raise ApiError(status_code=403, code="path_denied", message=str(exc)) from None
    except (MediaAutomationError, WorkspaceToolError) as exc:
        raise ApiError(status_code=400, code="media_error", message=str(exc)) from None

    _audit(
        request,
        actor_id=principal.actor_id,
        action="media.pillow.batch",
        outcome=AuditOutcome.ALLOWED,
        resource=f"{ws.name}:{len(items)}",
        reason=f"Processed {len(items)} image(s) safely with Pillow.",
    )
    return {"workspace": ws.name, "items": items, "total": len(items)}


@router.post("/photoshop/jsx")
def photoshop_jsx(
    payload: PhotoshopJsxRequest,
    request: Request,
    session: SessionDep,
    principal: AdminDep,
) -> dict[str, Any]:
    ws = _get_workspace(session, payload.workspace_id)
    spec = PhotoshopScriptSpec(
        source_path=payload.source_path,
        output_dir=payload.output_dir,
        output_format=payload.output_format,
        action_name=payload.action_name,
        action_set=payload.action_set,
        text_layer_name=payload.text_layer_name,
        text_layer_value=payload.text_layer_value,
        brightness=payload.brightness,
        contrast=payload.contrast,
    )
    try:
        result = generate_photoshop_jsx(
            Path(ws.root_path),
            spec,
            execute=payload.execute,
        )
    except WorkspacePathDeniedError as exc:
        _audit(
            request,
            actor_id=principal.actor_id,
            action="media.photoshop.jsx",
            outcome=AuditOutcome.DENIED,
            resource=payload.source_path,
            reason=str(exc),
        )
        raise ApiError(status_code=403, code="path_denied", message=str(exc)) from None
    except (MediaAutomationError, WorkspaceToolError) as exc:
        raise ApiError(status_code=400, code="media_error", message=str(exc)) from None

    _audit(
        request,
        actor_id=principal.actor_id,
        action="media.photoshop.jsx",
        outcome=AuditOutcome.ALLOWED,
        resource=f"{ws.name}:{result['script_path']}",
        reason=f"Generated Photoshop script for {payload.source_path}.",
    )
    return {"workspace": ws.name, **result}
