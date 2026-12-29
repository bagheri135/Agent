"""Tests for Phase 06 Remote Gateway device tokens, revocation, and Persian STT/TTS."""

from __future__ import annotations

import base64

from fastapi.testclient import TestClient

from agent.api.auth import SCOPE_ADMIN, SCOPE_AGENTS_READ, ApiToken, TokenRegistry, hash_token
from agent.audit import AuditEventType, AuditLog, AuditOutcome
from agent.main import create_app
from agent.remote_gateway import VoiceAudio, VoicePipeline, VoiceTranscript


class FakeSttBackend:
    """Mock Persian STT adapter."""

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        language: str = "fa",
        mime_type: str = "audio/wav",
    ) -> VoiceTranscript:
        _ = audio_bytes, mime_type
        return VoiceTranscript(text="سلام دستیار", language=language, backend="mock-stt")


class FakeTtsBackend:
    """Mock Persian TTS adapter."""

    def synthesize(
        self,
        text: str,
        *,
        language: str = "fa",
        voice: str = "default",
    ) -> VoiceAudio:
        _ = voice
        return VoiceAudio(
            audio_bytes=f"AUDIO:{text}".encode(),
            mime_type="audio/wav",
            language=language,
            backend="mock-tts",
        )


def _build_client() -> tuple[TestClient, AuditLog]:
    audit_log = AuditLog()
    registry = TokenRegistry(
        [
            ApiToken(
                actor_id="admin",
                token_sha256=hash_token("admin-token"),
                scopes=frozenset({SCOPE_ADMIN}),
            )
        ]
    )
    app = create_app(database=None, token_registry=registry, audit_log=audit_log)
    app.state.voice_pipeline = VoicePipeline(
        stt_backend=FakeSttBackend(),
        tts_backend=FakeTtsBackend(),
    )
    return TestClient(app), audit_log


def test_device_token_issue_auth_and_immediate_revocation() -> None:
    client, audit_log = _build_client()
    admin_headers = {"Authorization": "Bearer admin-token"}

    # 1. Issue per-device token for an Android phone
    issued = client.post(
        "/api/v1/gateway/devices",
        json={"name": "Mehdi Pixel", "platform": "android", "scopes": [SCOPE_AGENTS_READ]},
        headers=admin_headers,
    )
    assert issued.status_code == 201
    data = issued.json()
    device_id = data["device_id"]
    raw_token = data["bearer_token"]
    assert raw_token.startswith("agdev_")

    # 2. List devices MUST NEVER expose raw token or hash
    listed = client.get("/api/v1/gateway/devices", headers=admin_headers)
    assert listed.status_code == 200
    assert raw_token not in listed.text
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["active"] is True

    # 3. Revoke device token -> audited as DENIED and marked inactive
    revoked = client.delete(f"/api/v1/gateway/devices/{device_id}", headers=admin_headers)
    assert revoked.status_code == 200
    assert revoked.json()["active"] is False

    # 4. Revoked token MUST be rejected with 401
    attempt = client.get(
        "/api/v1/gateway/status",
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    assert attempt.status_code == 401
    assert any(
        ev.event_type == AuditEventType.PERMISSION_GRANT and ev.outcome == AuditOutcome.ALLOWED
        for ev in audit_log.events()
    )
    assert any(
        ev.event_type == AuditEventType.PERMISSION_DENIAL and ev.outcome == AuditOutcome.DENIED
        for ev in audit_log.events()
    )


def test_voice_stt_and_tts_persian_roundtrip() -> None:
    client, _ = _build_client()
    headers = {"Authorization": "Bearer admin-token"}

    audio_b64 = base64.b64encode(b"fake-wav-bytes").decode("ascii")
    stt = client.post(
        "/api/v1/gateway/voice/stt",
        json={"audio_base64": audio_b64, "language": "fa"},
        headers=headers,
    )
    assert stt.status_code == 200
    assert stt.json()["text"] == "سلام دستیار"
    assert stt.json()["language"] == "fa"

    tts = client.post(
        "/api/v1/gateway/voice/tts",
        json={"text": "در خدمتم", "language": "fa"},
        headers=headers,
    )
    assert tts.status_code == 200
    decoded = base64.b64decode(tts.json()["audio_base64"])
    assert decoded == "AUDIO:در خدمتم".encode()
    assert tts.json()["language"] == "fa"

    bad = client.post(
        "/api/v1/gateway/voice/stt",
        json={"audio_base64": "!!!not-base64!!!", "language": "fa"},
        headers=headers,
    )
    assert bad.status_code == 400
