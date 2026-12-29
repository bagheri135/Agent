"""Phase 06 Remote Gateway: revocable per-device tokens and Persian-ready STT/TTS layer."""

from __future__ import annotations

import importlib.util
import secrets
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import uuid4

from agent.api.auth import SCOPE_AGENTS_READ, ApiToken, TokenRegistry, hash_token
from agent.audit import AuditEventType, AuditLog, AuditOutcome

DevicePlatform = Literal["android", "ios", "laptop", "desktop", "other"]

MAX_STT_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_TTS_TEXT_CHARS = 2000


class GatewayError(ValueError):
    """Base error for remote gateway or voice pipeline operations."""


class VoiceBackendUnavailableError(GatewayError):
    """Raised when no STT or TTS backend is configured or installed."""


@dataclass(slots=True)
class DeviceRecord:
    """Metadata for a paired client device (never stores raw bearer token)."""

    device_id: str
    name: str
    platform: DevicePlatform
    scopes: tuple[str, ...]
    token_sha256: str
    created_at: datetime
    revoked_at: datetime | None = None

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


class DeviceTokenManager:
    """Issues and revokes isolated bearer tokens per mobile/laptop client device."""

    def __init__(self, *, token_registry: TokenRegistry | None = None) -> None:
        self._lock = threading.Lock()
        self._devices: dict[str, DeviceRecord] = {}
        self._token_registry = token_registry

    def bind_registry(self, registry: TokenRegistry) -> None:
        with self._lock:
            self._token_registry = registry

    def _audit(
        self,
        audit_log: AuditLog | None,
        *,
        event_type: AuditEventType,
        actor_id: str,
        action: str,
        outcome: AuditOutcome,
        resource: str,
        reason: str,
    ) -> None:
        if audit_log is None:
            return
        try:
            audit_log.append(
                event_type=event_type,
                occurred_at=datetime.now(UTC),
                actor_id=actor_id,
                action=action,
                outcome=outcome,
                resource=resource,
                reason=reason or action,
            )
        except Exception:
            return

    def issue_device_token(
        self,
        *,
        name: str,
        platform: DevicePlatform = "android",
        scopes: tuple[str, ...] = (SCOPE_AGENTS_READ,),
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> tuple[DeviceRecord, str]:
        """Create a unique per-device token, registering only its SHA-256 hash."""
        clean_name = name.strip()
        if not clean_name:
            raise GatewayError("Device name is required.")
        raw_token = f"agdev_{secrets.token_urlsafe(32)}"
        token_hash = hash_token(raw_token)
        device_id = str(uuid4())
        resolved_scopes = tuple(sorted({s.strip() for s in scopes if s.strip()})) or (
            SCOPE_AGENTS_READ,
        )
        record = DeviceRecord(
            device_id=device_id,
            name=clean_name,
            platform=platform,
            scopes=resolved_scopes,
            token_sha256=token_hash,
            created_at=datetime.now(UTC),
        )
        with self._lock:
            self._devices[device_id] = record
            registry = self._token_registry

        if registry is not None:
            registry.register(
                ApiToken(
                    actor_id=f"device:{device_id}",
                    token_sha256=token_hash,
                    scopes=frozenset(resolved_scopes),
                )
            )

        self._audit(
            audit_log,
            event_type=AuditEventType.PERMISSION_GRANT,
            actor_id=actor_id,
            action="gateway.device.issue",
            outcome=AuditOutcome.ALLOWED,
            resource=f"device:{device_id}",
            reason=f"Issued token for device '{clean_name}' ({platform}).",
        )
        return record, raw_token

    def list_devices(self) -> list[DeviceRecord]:
        with self._lock:
            return sorted(self._devices.values(), key=lambda d: d.created_at, reverse=True)

    def revoke_device(
        self,
        device_id: str,
        *,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> DeviceRecord:
        """Immediately revoke a device token so future API calls fail with 401."""
        with self._lock:
            record = self._devices.get(device_id)
            registry = self._token_registry
        if record is None:
            raise KeyError(device_id)
        if record.revoked_at is None:
            record.revoked_at = datetime.now(UTC)
            if registry is not None:
                # TokenRegistry supports revoking by actor_id or deleting hash if exposed.
                revoke_fn = getattr(registry, "revoke", None)
                if callable(revoke_fn):
                    revoke_fn(record.token_sha256)
                else:
                    tokens_map = getattr(registry, "_tokens", None)
                    if isinstance(tokens_map, dict):
                        tokens_map.pop(record.token_sha256, None)
        self._audit(
            audit_log,
            event_type=AuditEventType.PERMISSION_DENIAL,
            actor_id=actor_id,
            action="gateway.device.revoke",
            outcome=AuditOutcome.DENIED,
            resource=f"device:{device_id}",
            reason=f"Revoked token for device '{record.name}'.",
        )
        return record


@dataclass(frozen=True, slots=True)
class VoiceTranscript:
    """Result from Speech-to-Text transcription."""

    text: str
    language: str
    backend: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class VoiceAudio:
    """Result from Text-to-Speech synthesis."""

    audio_bytes: bytes
    mime_type: str
    language: str
    backend: str


class SttBackend(Protocol):
    """Speech-to-Text adapter supporting Persian ('fa') and other languages."""

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        language: str = "fa",
        mime_type: str = "audio/wav",
    ) -> VoiceTranscript: ...


class TtsBackend(Protocol):
    """Text-to-Speech adapter supporting Persian ('fa') and other languages."""

    def synthesize(
        self,
        text: str,
        *,
        language: str = "fa",
        voice: str = "default",
    ) -> VoiceAudio: ...


def check_voice_capabilities() -> dict[str, bool]:
    """Detect optional local STT/TTS libraries without importing them."""
    return {
        "faster_whisper": importlib.util.find_spec("faster_whisper") is not None,
        "whisper": importlib.util.find_spec("whisper") is not None,
        "edge_tts": importlib.util.find_spec("edge_tts") is not None,
        "pyttsx3": importlib.util.find_spec("pyttsx3") is not None,
    }


class VoicePipeline:
    """Safe wrapper enforcing payload limits around optional STT and TTS backends."""

    def __init__(
        self,
        *,
        stt_backend: SttBackend | None = None,
        tts_backend: TtsBackend | None = None,
    ) -> None:
        self._stt = stt_backend
        self._tts = tts_backend

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        language: str = "fa",
        mime_type: str = "audio/wav",
    ) -> VoiceTranscript:
        if not audio_bytes:
            raise GatewayError("Audio payload must not be empty.")
        if len(audio_bytes) > MAX_STT_AUDIO_BYTES:
            raise GatewayError("Audio payload exceeds maximum size (10 MB).")
        if self._stt is None:
            raise VoiceBackendUnavailableError(
                "No STT backend is configured. Install faster-whisper/whisper or attach a provider."
            )
        return self._stt.transcribe(audio_bytes, language=language, mime_type=mime_type)

    def synthesize(
        self,
        text: str,
        *,
        language: str = "fa",
        voice: str = "default",
    ) -> VoiceAudio:
        clean = text.strip()
        if not clean:
            raise GatewayError("Text for TTS synthesis must not be empty.")
        if len(clean) > MAX_TTS_TEXT_CHARS:
            raise GatewayError(f"Text exceeds maximum length ({MAX_TTS_TEXT_CHARS} chars).")
        if self._tts is None:
            raise VoiceBackendUnavailableError(
                "No TTS backend is configured. Install edge-tts/pyttsx3 or attach a provider."
            )
        return self._tts.synthesize(clean, language=language, voice=voice)
