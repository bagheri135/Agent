"""Management API for approved Workspaces, safe file tools, and diff-based approvals."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent.api.auth import SCOPE_ADMIN, SCOPE_AGENTS_READ, ApiPrincipal, require_scope
from agent.api.deps import get_session
from agent.api.errors import ApiError
from agent.audit import AuditEventType, AuditLog, AuditOutcome
from agent.db.models import Workspace
from agent.workspace_tools import (
    WorkspacePathDeniedError,
    WorkspaceToolError,
    apply_write_with_backup,
    build_write_proposal,
    list_files,
    read_file,
    search_files,
)

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])

SessionDep = Annotated[Session, Depends(get_session)]
ReadDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_AGENTS_READ))]
AdminDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_ADMIN))]


@dataclass(slots=True)
class PendingWriteApproval:
    """In-memory pending file modification awaiting explicit human approval."""

    approval_id: str
    workspace_id: str
    workspace_name: str
    root_path: str
    rel_path: str
    existed: bool
    diff: str
    new_content: str
    status: Literal["pending", "approved", "rejected"]
    created_at: datetime
    decided_at: datetime | None = None
    backup_path: str | None = None


class WorkspaceApprovalStore:
    """Thread-safe queue for file write proposals requiring human approval."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, PendingWriteApproval] = {}

    def add(self, item: PendingWriteApproval) -> PendingWriteApproval:
        with self._lock:
            self._items[item.approval_id] = item
        return item

    def get(self, approval_id: str) -> PendingWriteApproval | None:
        with self._lock:
            return self._items.get(approval_id)

    def list_all(self) -> list[PendingWriteApproval]:
        with self._lock:
            return sorted(self._items.values(), key=lambda x: x.created_at, reverse=True)


def _get_approval_store(request: Request) -> WorkspaceApprovalStore:
    store = getattr(request.app.state, "workspace_approval_store", None)
    if not isinstance(store, WorkspaceApprovalStore):
        store = WorkspaceApprovalStore()
        request.app.state.workspace_approval_store = store
    return store


def _audit(
    request: Request,
    *,
    actor_id: str,
    action: str,
    outcome: AuditOutcome,
    target: str,
    reason: str = "",
) -> None:
    audit_log: AuditLog | None = getattr(request.app.state, "audit_log", None)
    if audit_log is None:
        return
    try:
        audit_log.append(
            event_type=AuditEventType.FILESYSTEM_ACCESS,
            occurred_at=datetime.now(UTC),
            actor_id=actor_id,
            action=action,
            outcome=outcome,
            resource=target,
            reason=reason or action,
        )
    except Exception:
        return


class WorkspaceResponse(BaseModel):
    workspace_id: str
    name: str
    root_path: str
    created_at: datetime


class WorkspaceListResponse(BaseModel):
    items: list[WorkspaceResponse]
    total: int


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    root_path: str = Field(..., min_length=1, max_length=500)


class ListFilesRequest(BaseModel):
    path: str = ""
    max_entries: int = Field(default=200, ge=1, le=500)


class ReadFileRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=500)


class SearchFilesRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    max_results: int = Field(default=50, ge=1, le=100)


class ProposeWriteRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=500)
    content: str = Field(..., max_length=200_000)


class ApprovalResponse(BaseModel):
    approval_id: str
    workspace_id: str
    workspace_name: str
    path: str
    existed: bool
    diff: str
    status: Literal["pending", "approved", "rejected"]
    created_at: datetime
    decided_at: datetime | None = None
    backup_path: str | None = None


class ApprovalListResponse(BaseModel):
    items: list[ApprovalResponse]
    total: int


def _serialize_workspace(row: Workspace) -> WorkspaceResponse:
    return WorkspaceResponse(
        workspace_id=row.workspace_id,
        name=row.name,
        root_path=row.root_path,
        created_at=row.created_at,
    )


def _serialize_approval(item: PendingWriteApproval) -> ApprovalResponse:
    return ApprovalResponse(
        approval_id=item.approval_id,
        workspace_id=item.workspace_id,
        workspace_name=item.workspace_name,
        path=item.rel_path,
        existed=item.existed,
        diff=item.diff,
        status=item.status,
        created_at=item.created_at,
        decided_at=item.decided_at,
        backup_path=item.backup_path,
    )


def _get_workspace_or_404(session: Session, workspace_id: str) -> Workspace:
    row = session.get(Workspace, workspace_id)
    if row is None:
        raise ApiError(
            status_code=404,
            code="not_found",
            message=f"Workspace '{workspace_id}' was not found.",
        )
    return row


@router.get("/approvals", response_model=ApprovalListResponse)
def list_approvals(request: Request, principal: AdminDep) -> ApprovalListResponse:
    """List pending and decided file write proposals with their unified diffs."""
    _ = principal
    store = _get_approval_store(request)
    items = [_serialize_approval(item) for item in store.list_all()]
    return ApprovalListResponse(items=items, total=len(items))


@router.post("/approvals/{approval_id}/approve", response_model=ApprovalResponse)
def approve_write(
    approval_id: str,
    request: Request,
    principal: AdminDep,
) -> ApprovalResponse:
    """Approve a pending file write proposal, creating a .agent.bak copy when overwriting."""
    store = _get_approval_store(request)
    item = store.get(approval_id)
    if item is None:
        raise ApiError(status_code=404, code="not_found", message="Approval not found.")
    if item.status != "pending":
        raise ApiError(
            status_code=409,
            code="approval_already_decided",
            message=f"Approval is already '{item.status}'.",
        )
    try:
        result = apply_write_with_backup(Path(item.root_path), item.rel_path, item.new_content)
    except WorkspacePathDeniedError as exc:
        _audit(
            request,
            actor_id=principal.actor_id,
            action="workspace.write",
            outcome=AuditOutcome.DENIED,
            target=item.rel_path,
            reason=str(exc),
        )
        raise ApiError(status_code=403, code="path_denied", message=str(exc)) from None
    except WorkspaceToolError as exc:
        raise ApiError(status_code=400, code="workspace_error", message=str(exc)) from None

    item.status = "approved"
    item.decided_at = datetime.now(UTC)
    item.backup_path = result["backup_path"]
    _audit(
        request,
        actor_id=principal.actor_id,
        action="workspace.write_approved",
        outcome=AuditOutcome.ALLOWED,
        target=f"{item.workspace_name}:{item.rel_path}",
    )
    return _serialize_approval(item)


@router.post("/approvals/{approval_id}/reject", response_model=ApprovalResponse)
def reject_write(
    approval_id: str,
    request: Request,
    principal: AdminDep,
) -> ApprovalResponse:
    """Reject a pending file write proposal without modifying any file on disk."""
    store = _get_approval_store(request)
    item = store.get(approval_id)
    if item is None:
        raise ApiError(status_code=404, code="not_found", message="Approval not found.")
    if item.status != "pending":
        raise ApiError(
            status_code=409,
            code="approval_already_decided",
            message=f"Approval is already '{item.status}'.",
        )
    item.status = "rejected"
    item.decided_at = datetime.now(UTC)
    _audit(
        request,
        actor_id=principal.actor_id,
        action="workspace.write_rejected",
        outcome=AuditOutcome.DENIED,
        target=f"{item.workspace_name}:{item.rel_path}",
    )
    return _serialize_approval(item)


@router.get("", response_model=WorkspaceListResponse)
def list_workspaces(session: SessionDep, principal: ReadDep) -> WorkspaceListResponse:
    """List approved local project workspaces."""
    _ = principal
    rows = session.scalars(select(Workspace).order_by(Workspace.name)).all()
    items = [_serialize_workspace(r) for r in rows]
    return WorkspaceListResponse(items=items, total=len(items))


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
def create_workspace(
    payload: CreateWorkspaceRequest,
    session: SessionDep,
    principal: AdminDep,
) -> WorkspaceResponse:
    """Register an existing local directory as an approved workspace."""
    _ = principal
    name = payload.name.strip()
    raw_root = payload.root_path.strip()
    resolved = Path(raw_root).resolve()
    if not name:
        raise ApiError(status_code=422, code="validation_error", message="name is required.")
    if not resolved.exists() or not resolved.is_dir():
        raise ApiError(
            status_code=422,
            code="validation_error",
            message="root_path must be an existing directory on this machine.",
        )
    existing = session.scalars(select(Workspace).where(Workspace.name == name)).first()
    if existing is not None:
        raise ApiError(
            status_code=409,
            code="conflict",
            message=f"Workspace '{name}' already exists.",
        )
    row = Workspace(
        workspace_id=str(uuid4()),
        name=name,
        root_path=str(resolved),
        created_at=datetime.now(UTC),
    )
    session.add(row)
    session.flush()
    return _serialize_workspace(row)


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace(
    workspace_id: str,
    session: SessionDep,
    principal: AdminDep,
) -> Response:
    """Remove an approved workspace registration (never deletes project files on disk)."""
    _ = principal
    row = _get_workspace_or_404(session, workspace_id)
    session.delete(row)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{workspace_id}/list")
def list_workspace_files(
    workspace_id: str,
    payload: ListFilesRequest,
    request: Request,
    session: SessionDep,
    principal: AdminDep,
) -> dict:
    row = _get_workspace_or_404(session, workspace_id)
    try:
        items = list_files(Path(row.root_path), payload.path, max_entries=payload.max_entries)
    except WorkspacePathDeniedError as exc:
        _audit(
            request,
            actor_id=principal.actor_id,
            action="workspace.list",
            outcome=AuditOutcome.DENIED,
            target=payload.path,
            reason=str(exc),
        )
        raise ApiError(status_code=403, code="path_denied", message=str(exc)) from None
    except WorkspaceToolError as exc:
        raise ApiError(status_code=400, code="workspace_error", message=str(exc)) from None
    _audit(
        request,
        actor_id=principal.actor_id,
        action="workspace.list",
        outcome=AuditOutcome.ALLOWED,
        target=f"{row.name}:{payload.path or '.'}",
    )
    return {"workspace": row.name, "items": items, "total": len(items)}


@router.post("/{workspace_id}/read")
def read_workspace_file(
    workspace_id: str,
    payload: ReadFileRequest,
    request: Request,
    session: SessionDep,
    principal: AdminDep,
) -> dict:
    row = _get_workspace_or_404(session, workspace_id)
    try:
        data = read_file(Path(row.root_path), payload.path)
    except WorkspacePathDeniedError as exc:
        _audit(
            request,
            actor_id=principal.actor_id,
            action="workspace.read",
            outcome=AuditOutcome.DENIED,
            target=payload.path,
            reason=str(exc),
        )
        raise ApiError(status_code=403, code="path_denied", message=str(exc)) from None
    except WorkspaceToolError as exc:
        raise ApiError(status_code=400, code="workspace_error", message=str(exc)) from None
    _audit(
        request,
        actor_id=principal.actor_id,
        action="workspace.read",
        outcome=AuditOutcome.ALLOWED,
        target=f"{row.name}:{data['path']}",
    )
    return {"workspace": row.name, **data}


@router.post("/{workspace_id}/search")
def search_workspace_files(
    workspace_id: str,
    payload: SearchFilesRequest,
    request: Request,
    session: SessionDep,
    principal: AdminDep,
) -> dict:
    row = _get_workspace_or_404(session, workspace_id)
    try:
        matches = search_files(
            Path(row.root_path),
            payload.query,
            max_results=payload.max_results,
        )
    except WorkspaceToolError as exc:
        raise ApiError(status_code=400, code="workspace_error", message=str(exc)) from None
    _audit(
        request,
        actor_id=principal.actor_id,
        action="workspace.search",
        outcome=AuditOutcome.ALLOWED,
        target=f"{row.name}:{payload.query}",
    )
    return {"workspace": row.name, "matches": matches, "total": len(matches)}


@router.post(
    "/{workspace_id}/propose-write",
    response_model=ApprovalResponse,
    status_code=status.HTTP_201_CREATED,
)
def propose_workspace_write(
    workspace_id: str,
    payload: ProposeWriteRequest,
    request: Request,
    session: SessionDep,
    principal: AdminDep,
) -> ApprovalResponse:
    """Create a unified diff preview and queue a pending approval before touching any file."""
    row = _get_workspace_or_404(session, workspace_id)
    try:
        proposal = build_write_proposal(Path(row.root_path), payload.path, payload.content)
    except WorkspacePathDeniedError as exc:
        _audit(
            request,
            actor_id=principal.actor_id,
            action="workspace.propose_write",
            outcome=AuditOutcome.DENIED,
            target=payload.path,
            reason=str(exc),
        )
        raise ApiError(status_code=403, code="path_denied", message=str(exc)) from None
    except WorkspaceToolError as exc:
        raise ApiError(status_code=400, code="workspace_error", message=str(exc)) from None

    item = PendingWriteApproval(
        approval_id=str(uuid4()),
        workspace_id=row.workspace_id,
        workspace_name=row.name,
        root_path=row.root_path,
        rel_path=proposal.path,
        existed=proposal.existed,
        diff=proposal.diff,
        new_content=proposal.new_content,
        status="pending",
        created_at=datetime.now(UTC),
    )
    store = _get_approval_store(request)
    store.add(item)
    _audit(
        request,
        actor_id=principal.actor_id,
        action="workspace.propose_write",
        outcome=AuditOutcome.ALLOWED,
        target=f"{row.name}:{proposal.path}",
    )
    return _serialize_approval(item)
