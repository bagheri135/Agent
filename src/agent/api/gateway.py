"""Management API for Phase 06 Remote Gateway (device tokens) and Voice (STT/TTS)."""

from __future__ import annotations

import base64
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from agent.api.auth import SCOPE_ADMIN, SCOPE_AGENTS_READ, ApiPrincipal, require_scope
from agent.api.errors import ApiError
from agent.audit import AuditLog
from agent.remote_gateway import (
    DevicePlatform,
    DeviceRecord,
    DeviceTokenManager,
    GatewayError,
    VoiceBackendUnavailableError,
    VoicePipeline,
    check_voice_capabilities,
)

router = APIRouter(prefix="/api/v1/gateway", tags=["gateway"])

AdminDep = Annotated[ApiPrincipal, Depends(require_scope(SCOPE_ADMIN))]


def _get_device_manager(request: Request) -> DeviceTokenManager:
    mgr = getattr(request.app.state, "device_token_manager", None)
    if not isinstance(mgr, DeviceTokenManager):
        mgr = DeviceTokenManager(token_registry=getattr(request.app.state, "token_registry", None))
        request.app.state.device_token_manager = mgr
    elif getattr(mgr, "_token_registry", None) is None:
        mgr.bind_registry(getattr(request.app.state, "token_registry", None))
    return mgr


def _get_voice_pipeline(request: Request) -> VoicePipeline:
    vp = getattr(request.app.state, "voice_pipeline", None)
    if not isinstance(vp, VoicePipeline):
        vp = VoicePipeline()
        request.app.state.voice_pipeline = vp
    return vp


def _get_audit(request: Request) -> AuditLog | None:
    return getattr(request.app.state, "audit_log", None)


class IssueDeviceRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    platform: DevicePlatform = "android"
    scopes: list[str] = Field(default_factory=lambda: [SCOPE_AGENTS_READ])


class DeviceResponse(BaseModel):
    device_id: str
    name: str
    platform: DevicePlatform
    scopes: list[str]
    active: bool
    created_at: datetime
    revoked_at: datetime | None = None


class IssueDeviceResponse(DeviceResponse):
    bearer_token: str


class SttRequest(BaseModel):
    audio_base64: str = Field(..., min_length=1)
    language: str = Field(default="fa", min_length=2, max_length=12)
    mime_type: str = Field(default="audio/wav", max_length=64)


class TtsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    language: str = Field(default="fa", min_length=2, max_length=12)
    voice: str = Field(default="default", max_length=64)


def _serialize_device(rec: DeviceRecord) -> DeviceResponse:
    return DeviceResponse(
        device_id=rec.device_id,
        name=rec.name,
        platform=rec.platform,
        scopes=list(rec.scopes),
        active=rec.is_active,
        created_at=rec.created_at,
        revoked_at=rec.revoked_at,
    )


@router.get("/status")
def gateway_status(request: Request, principal: AdminDep) -> dict[str, Any]:
    _ = principal
    mgr = _get_device_manager(request)
    devices = mgr.list_devices()
    return {
        "active_devices": sum(1 for d in devices if d.is_active),
        "total_devices": len(devices),
        "voice_capabilities": check_voice_capabilities(),
        "recommended_transports": ["tailscale", "wireguard", "https_reverse_proxy"],
    }


@router.get("/devices")
def list_devices(request: Request, principal: AdminDep) -> dict[str, Any]:
    _ = principal
    items = [_serialize_device(d) for d in _get_device_manager(request).list_devices()]
    return {"items": items, "total": len(items)}


@router.post("/devices", response_model=IssueDeviceResponse, status_code=status.HTTP_201_CREATED)
def issue_device(
    payload: IssueDeviceRequest,
    request: Request,
    principal: AdminDep,
) -> IssueDeviceResponse:
    mgr = _get_device_manager(request)
    try:
        rec, raw_token = mgr.issue_device_token(
            name=payload.name,
            platform=payload.platform,
            scopes=tuple(payload.scopes),
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except GatewayError as exc:
        raise ApiError(status_code=400, code="gateway_error", message=str(exc)) from None
    base = _serialize_device(rec).model_dump()
    return IssueDeviceResponse(**base, bearer_token=raw_token)


@router.delete("/devices/{device_id}", response_model=DeviceResponse)
def revoke_device(
    device_id: str,
    request: Request,
    principal: AdminDep,
) -> DeviceResponse:
    mgr = _get_device_manager(request)
    try:
        rec = mgr.revoke_device(
            device_id,
            actor_id=principal.actor_id,
            audit_log=_get_audit(request),
        )
    except KeyError:
        raise ApiError(status_code=404, code="not_found", message="Device not found.") from None
    return _serialize_device(rec)


@router.post("/voice/stt")
def voice_stt(
    payload: SttRequest,
    request: Request,
    principal: AdminDep,
) -> dict[str, Any]:
    _ = principal
    try:
        audio_bytes = base64.b64decode(payload.audio_base64, validate=True)
    except Exception:
        raise ApiError(
            status_code=400,
            code="validation_error",
            message="audio_base64 must be valid base64.",
        ) from None
    vp = _get_voice_pipeline(request)
    try:
        res = vp.transcribe(
            audio_bytes,
            language=payload.language,
            mime_type=payload.mime_type,
        )
    except VoiceBackendUnavailableError as exc:
        raise ApiError(status_code=503, code="voice_unavailable", message=str(exc)) from None
    except GatewayError as exc:
        raise ApiError(status_code=400, code="validation_error", message=str(exc)) from None
    return {
        "text": res.text,
        "language": res.language,
        "backend": res.backend,
        "metadata": res.metadata,
    }


@router.post("/voice/tts")
def voice_tts(
    payload: TtsRequest,
    request: Request,
    principal: AdminDep,
) -> dict[str, Any]:
    _ = principal
    vp = _get_voice_pipeline(request)
    try:
        res = vp.synthesize(
            payload.text,
            language=payload.language,
            voice=payload.voice,
        )
    except VoiceBackendUnavailableError as exc:
        raise ApiError(status_code=503, code="voice_unavailable", message=str(exc)) from None
    except GatewayError as exc:
        raise ApiError(status_code=400, code="validation_error", message=str(exc)) from None
    return {
        "audio_base64": base64.b64encode(res.audio_bytes).decode("ascii"),
        "mime_type": res.mime_type,
        "language": res.language,
        "backend": res.backend,
    }
