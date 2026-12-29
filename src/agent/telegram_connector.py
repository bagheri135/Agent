"""Phase 05 Telegram Connector: SecretStore-backed Bot API, optional MTProto, digest & approvals."""

from __future__ import annotations

import importlib.util
import json
import threading
import time
import urllib.parse
import urllib.request
from collections import Counter, deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import uuid4

from agent.audit import AuditEventType, AuditLog, AuditOutcome
from agent.plugin_sdk import create_manifest
from agent.plugins import ExtensionAPI, PluginManifest
from agent.secrets import SecretNotFoundError, SecretRef, SecretStore

SECRET_BOT_TOKEN = SecretRef("telegram.bot_token")
SECRET_MTPROTO_API_ID = SecretRef("telegram.mtproto_api_id")
SECRET_MTPROTO_API_HASH = SecretRef("telegram.mtproto_api_hash")
SECRET_MTPROTO_SESSION = SecretRef("telegram.mtproto_session")


class TelegramConnectorError(ValueError):
    """Base error for Telegram connector validation or delivery failures."""


class TelegramRateLimitError(TelegramConnectorError):
    """Raised when outgoing reply rate exceeds the configured per-minute limit."""


class TelegramChatNotAllowedError(TelegramConnectorError):
    """Raised when attempting to send to a chat_id outside the allowlist."""


@dataclass(frozen=True, slots=True)
class TelegramMessage:
    """Normalized incoming message from Bot API or optional MTProto user client."""

    message_id: str
    chat_id: str
    sender: str
    text: str
    received_at: datetime
    source: Literal["bot", "mtproto"] = "bot"


@dataclass(slots=True)
class PendingTelegramReply:
    """Outgoing reply draft requiring explicit human approval before dispatch."""

    approval_id: str
    chat_id: str
    text: str
    status: Literal["pending", "approved", "rejected"]
    created_at: datetime
    decided_at: datetime | None = None
    delivery: dict[str, Any] = field(default_factory=dict)


class TelegramTransport(Protocol):
    """Transport abstraction for Telegram Bot API calls (mockable in tests)."""

    def fetch_updates(self, bot_token: str, *, limit: int = 50) -> list[TelegramMessage]: ...

    def send_message(self, bot_token: str, chat_id: str, text: str) -> dict[str, Any]: ...


class TelegramBotHttpTransport:
    """Official Telegram Bot API HTTPS transport."""

    def __init__(self, *, timeout_seconds: float = 15.0) -> None:
        self._timeout = timeout_seconds

    def fetch_updates(self, bot_token: str, *, limit: int = 50) -> list[TelegramMessage]:
        query = urllib.parse.urlencode({"limit": max(1, min(limit, 100))})
        url = f"https://api.telegram.org/bot{bot_token}/getUpdates?{query}"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=self._timeout) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
        messages: list[TelegramMessage] = []
        for item in data.get("result") or []:
            msg = item.get("message") or item.get("edited_message")
            if not isinstance(msg, dict):
                continue
            chat = msg.get("chat") or {}
            sender = msg.get("from") or {}
            text = str(msg.get("text") or "").strip()
            if not text:
                continue
            ts = msg.get("date")
            received = (
                datetime.fromtimestamp(ts, tz=UTC)
                if isinstance(ts, (int, float))
                else datetime.now(UTC)
            )
            messages.append(
                TelegramMessage(
                    message_id=str(msg.get("message_id") or item.get("update_id") or uuid4()),
                    chat_id=str(chat.get("id") or ""),
                    sender=str(sender.get("username") or sender.get("first_name") or "unknown"),
                    text=text,
                    received_at=received,
                    source="bot",
                )
            )
        return messages

    def send_message(self, bot_token: str, chat_id: str, text: str) -> dict[str, Any]:
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        body = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self._timeout) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
        return {
            "ok": bool(data.get("ok", False)),
            "message_id": (data.get("result") or {}).get("message_id"),
        }


def is_telethon_installed() -> bool:
    """Return True if optional MTProto dependency 'telethon' is installed."""
    return importlib.util.find_spec("telethon") is not None


def build_message_digest(
    messages: Sequence[TelegramMessage],
    *,
    max_highlights: int = 10,
) -> dict[str, Any]:
    """Summarize normalized Telegram messages into per-chat counts and highlights."""
    if not messages:
        return {
            "total_messages": 0,
            "chats": {},
            "highlights": [],
            "summary": "No messages available for digest.",
        }
    counts = Counter(m.chat_id for m in messages)
    latest = sorted(messages, key=lambda m: m.received_at, reverse=True)[: max(1, max_highlights)]
    highlights = [
        {
            "chat_id": m.chat_id,
            "sender": m.sender,
            "text": m.text[:240],
            "received_at": m.received_at.isoformat(),
            "source": m.source,
        }
        for m in latest
    ]
    summary = (
        f"{len(messages)} message(s) across {len(counts)} chat(s). "
        f"Latest from {latest[0].sender} ({latest[0].chat_id})."
    )
    return {
        "total_messages": len(messages),
        "chats": dict(counts),
        "highlights": highlights,
        "summary": summary,
    }


class TelegramService:
    """Thread-safe service enforcing SecretStore storage, allowlist, approvals, and rate limit."""

    def __init__(
        self,
        *,
        transport: TelegramTransport | None = None,
        max_sends_per_minute: int = 10,
    ) -> None:
        self._transport: TelegramTransport = transport or TelegramBotHttpTransport()
        self._lock = threading.Lock()
        self._allowed_chat_ids: list[str] = []
        self._digest_cadence: Literal["hourly", "daily", "manual"] = "daily"
        self._messages: list[TelegramMessage] = []
        self._approvals: dict[str, PendingTelegramReply] = {}
        self._send_timestamps: deque[float] = deque()
        self._max_sends_per_minute = max(1, max_sends_per_minute)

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

    def _has_secret(self, store: SecretStore | None, ref: SecretRef) -> bool:
        if store is None:
            return False
        try:
            return bool(store.exists(ref))
        except Exception:
            return False

    def _get_bot_token(self, store: SecretStore) -> str:
        try:
            token = store.get(SECRET_BOT_TOKEN).strip()
        except SecretNotFoundError as exc:
            raise TelegramConnectorError(
                "Telegram bot token is not configured in SecretStore."
            ) from exc
        if not token:
            raise TelegramConnectorError("Telegram bot token is empty.")
        return token

    def get_status(self, *, secret_store: SecretStore | None) -> dict[str, Any]:
        with self._lock:
            allowed = list(self._allowed_chat_ids)
            cadence = self._digest_cadence
            pending = sum(1 for a in self._approvals.values() if a.status == "pending")
            cached_msgs = len(self._messages)
        return {
            "has_bot_token": self._has_secret(secret_store, SECRET_BOT_TOKEN),
            "has_mtproto_credentials": (
                self._has_secret(secret_store, SECRET_MTPROTO_API_ID)
                and self._has_secret(secret_store, SECRET_MTPROTO_API_HASH)
            ),
            "has_mtproto_session": self._has_secret(secret_store, SECRET_MTPROTO_SESSION),
            "telethon_installed": is_telethon_installed(),
            "allowed_chat_ids": allowed,
            "digest_cadence": cadence,
            "max_sends_per_minute": self._max_sends_per_minute,
            "cached_messages": cached_msgs,
            "pending_approvals": pending,
        }

    def update_config(
        self,
        *,
        secret_store: SecretStore,
        bot_token: str | None = None,
        mtproto_api_id: str | None = None,
        mtproto_api_hash: str | None = None,
        mtproto_session: str | None = None,
        allowed_chat_ids: Sequence[str] | None = None,
        digest_cadence: Literal["hourly", "daily", "manual"] | None = None,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> dict[str, Any]:
        if bot_token and bot_token.strip():
            secret_store.set(SECRET_BOT_TOKEN, bot_token.strip())
        if mtproto_api_id and mtproto_api_id.strip():
            secret_store.set(SECRET_MTPROTO_API_ID, mtproto_api_id.strip())
        if mtproto_api_hash and mtproto_api_hash.strip():
            secret_store.set(SECRET_MTPROTO_API_HASH, mtproto_api_hash.strip())
        if mtproto_session and mtproto_session.strip():
            secret_store.set(SECRET_MTPROTO_SESSION, mtproto_session.strip())

        with self._lock:
            if allowed_chat_ids is not None:
                self._allowed_chat_ids = [c.strip() for c in allowed_chat_ids if c.strip()]
            if digest_cadence is not None:
                self._digest_cadence = digest_cadence

        self._audit(
            audit_log,
            event_type=AuditEventType.SECRET_ACCESS,
            actor_id=actor_id,
            action="telegram.config.update",
            outcome=AuditOutcome.ALLOWED,
            resource="telegram.config",
            reason="Updated Telegram configuration in SecretStore.",
        )
        return self.get_status(secret_store=secret_store)

    def fetch_messages(
        self,
        *,
        secret_store: SecretStore,
        limit: int = 50,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> list[TelegramMessage]:
        token = self._get_bot_token(secret_store)
        fetched = self._transport.fetch_updates(token, limit=limit)
        with self._lock:
            seen_ids = {m.message_id for m in self._messages}
            for msg in fetched:
                if msg.message_id not in seen_ids:
                    self._messages.append(msg)
                    seen_ids.add(msg.message_id)
            snapshot = list(self._messages)
        self._audit(
            audit_log,
            event_type=AuditEventType.TOOL_INVOCATION,
            actor_id=actor_id,
            action="telegram.fetch",
            outcome=AuditOutcome.ALLOWED,
            resource="telegram.bot_api",
            reason=f"Fetched {len(fetched)} message(s).",
        )
        return snapshot

    def digest(self, *, max_highlights: int = 10) -> dict[str, Any]:
        with self._lock:
            allowed = set(self._allowed_chat_ids)
            msgs = (
                [m for m in self._messages if m.chat_id in allowed]
                if allowed
                else list(self._messages)
            )
        return build_message_digest(msgs, max_highlights=max_highlights)

    def propose_reply(
        self,
        *,
        chat_id: str,
        text: str,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> PendingTelegramReply:
        cid = chat_id.strip()
        body = text.strip()
        if not cid or not body:
            raise TelegramConnectorError("chat_id and text are required.")
        item = PendingTelegramReply(
            approval_id=str(uuid4()),
            chat_id=cid,
            text=body,
            status="pending",
            created_at=datetime.now(UTC),
        )
        with self._lock:
            self._approvals[item.approval_id] = item
        self._audit(
            audit_log,
            event_type=AuditEventType.APPROVAL_REQUEST,
            actor_id=actor_id,
            action="telegram.reply.propose",
            outcome=AuditOutcome.ALLOWED,
            resource=f"chat:{cid}",
            reason="Queued outgoing Telegram reply for human approval.",
        )
        return item

    def list_approvals(self) -> list[PendingTelegramReply]:
        with self._lock:
            return sorted(self._approvals.values(), key=lambda x: x.created_at, reverse=True)

    def _check_rate_limit(self) -> None:
        now = time.monotonic()
        with self._lock:
            while self._send_timestamps and now - self._send_timestamps[0] > 60.0:
                self._send_timestamps.popleft()
            if len(self._send_timestamps) >= self._max_sends_per_minute:
                raise TelegramRateLimitError(
                    f"Rate limit exceeded ({self._max_sends_per_minute} messages/minute)."
                )
            self._send_timestamps.append(now)

    def approve_reply(
        self,
        approval_id: str,
        *,
        secret_store: SecretStore,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> PendingTelegramReply:
        with self._lock:
            item = self._approvals.get(approval_id)
            allowed = set(self._allowed_chat_ids)
        if item is None:
            raise KeyError(approval_id)
        if item.status != "pending":
            raise TelegramConnectorError(f"Approval is already '{item.status}'.")
        if item.chat_id not in allowed:
            self._audit(
                audit_log,
                event_type=AuditEventType.PERMISSION_DENIAL,
                actor_id=actor_id,
                action="telegram.reply.send",
                outcome=AuditOutcome.DENIED,
                resource=f"chat:{item.chat_id}",
                reason="chat_id is not in allowed_chat_ids.",
            )
            raise TelegramChatNotAllowedError(
                f"Chat '{item.chat_id}' is not in allowed_chat_ids."
            )
        self._check_rate_limit()
        token = self._get_bot_token(secret_store)
        delivery = self._transport.send_message(token, item.chat_id, item.text)
        item.status = "approved"
        item.decided_at = datetime.now(UTC)
        item.delivery = delivery
        self._audit(
            audit_log,
            event_type=AuditEventType.APPROVAL_DECISION,
            actor_id=actor_id,
            action="telegram.reply.approve",
            outcome=AuditOutcome.ALLOWED,
            resource=f"chat:{item.chat_id}",
            reason="Approved and sent Telegram reply.",
        )
        return item

    def reject_reply(
        self,
        approval_id: str,
        *,
        actor_id: str = "admin",
        audit_log: AuditLog | None = None,
    ) -> PendingTelegramReply:
        with self._lock:
            item = self._approvals.get(approval_id)
        if item is None:
            raise KeyError(approval_id)
        if item.status != "pending":
            raise TelegramConnectorError(f"Approval is already '{item.status}'.")
        item.status = "rejected"
        item.decided_at = datetime.now(UTC)
        self._audit(
            audit_log,
            event_type=AuditEventType.APPROVAL_DECISION,
            actor_id=actor_id,
            action="telegram.reply.reject",
            outcome=AuditOutcome.DENIED,
            resource=f"chat:{item.chat_id}",
            reason="Rejected outgoing Telegram reply.",
        )
        return item


class TelegramConnectorPlugin:
    """Official connector plugin manifest & ExtensionAPI registration for Telegram."""

    def __init__(self, *, service: TelegramService | None = None, version: str = "1.0.0") -> None:
        self._service = service or TelegramService()
        self._manifest = create_manifest(
            plugin_id="agent.telegram-connector",
            name="Telegram Connector",
            version=version,
            entrypoint="agent.telegram_connector:TelegramConnectorPlugin",
            extension_types=("connector",),
            description=(
                "SecretStore-backed Telegram Bot API, optional MTProto, digest & approvals."
            ),
            author="Agent Core Team",
            min_core_version="0.1.0",
            requested_permissions=("connector.telegram", "secret.telegram"),
            trusted=True,
        )

    @property
    def manifest(self) -> PluginManifest:
        return self._manifest

    @property
    def service(self) -> TelegramService:
        return self._service

    def register(self, api: ExtensionAPI) -> None:
        api.register(
            plugin_id=self._manifest.plugin_id,
            extension_type="connector",
            name="telegram",
            target=self._service,
            metadata={"supports_bot_api": True, "supports_optional_mtproto": True},
        )
