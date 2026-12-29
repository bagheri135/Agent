"""Management API for Phase 05 Telegram Connector."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from agent.api.auth import SCOPE_ADMIN, ApiPrincipal, require_scope
from agent.api.errors import ApiError
from agent.audit import AuditLog
from agent.secrets import SecretStore, create_secret_store
from agent.telegram_connector import (
    PendingTelegramReply,
    TelegramChatNotAllowedError,
    TelegramConnectorError,
    TelegramRateLimitError,
    TelegramService,
)

router = APIRouter(prefix="/api/v1/telegram", tags=["telegram"])

AdminDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_ADMIN))]


def _get_service(request: Request) -> TelegramService:
    svc = getattr(request.app.state, "telegram_service", None)
    if not isinstance(svc, TelegramService):
        svc = TelegramService()
        request.app.state.telegram_service = svc
    return svc


def _get_secret_store(request: Request) -> SecretStore:
    store = getattr(request.app.state, "secret_store", None)
    if store is None:
        store = create_secret_store()
        request.app.state.secret_store = store
    return store


def _get_audit(request: Request) -> AuditLog | None:
    return getattr(request.app.state, "audit_log", None)


class TelegramConfigRequest(BaseModel):
    bot_token: str | None = Field(default=None, max_length=256)
    mtproto_api_id: str | None = Field(default=None, max_length=64)
    mtproto_api_hash: str | None = Field(default=None, max_length=128)
    mtproto_session: str | None = Field(default=None, max_length=4096)
    allowed_chat_ids: list[str] | None = None
    digest_cadence: Literal["hourly", "daily", "manual"] | None = None


class ProposeReplyRequest(BaseModel):
    chat_id: str = Field(..., min_length=1, max_length=64)
    text: str = Field(..., min_length=1, max_length=4096)


class TelegramApprovalResponse(BaseModel):
    approval_id: str
    chat_id: str
    text: str
    status: Literal["pending", "approved", "rejected"]
    created_at: datetime
    decided_at: datetime | None = None
    delivery: dict[str, Any] = {}


def _serialize_approval(item: PendingTelegramReply) -> TelegramApprovalResponse:
    return TelegramApprovalResponse(
        approval_id=item.approval_id,
        chat_id=item.chat_id,
        text=item.text,
        status=item.status,
        created_at=item.created_at,
        decided_at=item.decided_at,
        delivery=dict(item.delivery),
    )


@router.get("/status")
def telegram_status(request: Request, principal: AdminDep) -> dict[str, Any]:
    _ = principal
    svc = _get_service(request)
    store = getattr(request.app.state, "secret_store", None)
    return svc.get_status(secret_store=store)


@router.put("/config")
def telegram_config(
    payload: TelegramConfigRequest,
    request: Request,
    principal: AdminDep,
) -> dict[str, Any]:
    svc = _get_service(request)
    store = _get_secret_store(request)
    return svc.update_config(
        secret_store=store,
        bot_token=payload.bot_token,
        mtproto_api_id=payload.mtproto_api_id,
        mtproto_api_hash=payload.mtproto_api_hash,
        mtproto_session=payload.mtproto_session,
        allowed_chat_ids=payload.allowed_chat_ids,
        digest_cadence=payload.digest_cadence,
        actor_id=principal.actor_id,
        audit_log=_get_audit(request),
    )


@router.post("/fetch")
def telegram_fetch(request: Request, principal: AdminDep) -> dict[str, Any]:
    svc = _get_service(request)
    store = _get_secret_store(request)
    try:
        msgs = svc.fetch_messages(
            secret_store=store,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except TelegramConnectorError as exc:
        raise ApiError(status_code=400, code="telegram_error", message=str(exc)) from None
    return {"total": len(msgs)}


@router.get("/digest")
def telegram_digest(request: Request, principal: AdminDep) -> dict[str, Any]:
    _ = principal
    return _get_service(request).digest()


@router.get("/approvals")
def telegram_list_approvals(request: Request, principal: AdminDep) -> dict[str, Any]:
    _ = principal
    items = [_serialize_approval(x) for x in _get_service(request).list_approvals()]
    return {"items": items, "total": len(items)}


@router.post(
    "/replies/propose",
    response_model=TelegramApprovalResponse,
    status_code=status.HTTP_201_CREATED,
)
def telegram_propose_reply(
    payload: ProposeReplyRequest,
    request: Request,
    principal: AdminDep,
) -> TelegramApprovalResponse:
    svc = _get_service(request)
    try:
        item = svc.propose_reply(
            chat_id=payload.chat_id,
            text=payload.text,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except TelegramConnectorError as exc:
        raise ApiError(status_code=400, code="validation_error", message=str(exc)) from None
    return _serialize_approval(item)


@router.post("/approvals/{approval_id}/approve", response_model=TelegramApprovalResponse)
def telegram_approve_reply(
    approval_id: str,
    request: Request,
    principal: AdminDep,
) -> TelegramApprovalResponse:
    svc = _get_service(request)
    store = _get_secret_store(request)
    try:
        item = svc.approve_reply(
            approval_id,
            secret_store=store,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except KeyError:
        raise ApiError(status_code=404, code="not_found", message="Approval not found.") from None
    except TelegramChatNotAllowedError as exc:
        raise ApiError(status_code=403, code="chat_not_allowed", message=str(exc)) from None
    except TelegramRateLimitError as exc:
        raise ApiError(status_code=429, code="rate_limited", message=str(exc)) from None
    except TelegramConnectorError as exc:
        raise ApiError(status_code=409, code="telegram_conflict", message=str(exc)) from None
    return _serialize_approval(item)


@router.post("/approvals/{approval_id}/reject", response_model=TelegramApprovalResponse)
def telegram_reject_reply(
    approval_id: str,
    request: Request,
    principal: AdminDep,
) -> TelegramApprovalResponse:
    svc = _get_service(request)
    try:
        item = svc.reject_reply(
            approval_id,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except KeyError:
        raise ApiError(status_code=404, code="not_found", message="Approval not found.") from None
    except TelegramConnectorError as exc:
        raise ApiError(status_code=409, code="telegram_conflict", message=str(exc)) from None
    return _serialize_approval(item)
