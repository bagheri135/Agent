"""Bearer-token authentication and scope authorization for Management API (p7-auth)."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request

from agent.api.errors import ApiError
from agent.audit import AuditEventType, AuditLog, AuditOutcome

SCOPE_AGENTS_READ = "agents:read"
SCOPE_AGENTS_WRITE = "agents:write"
SCOPE_TASKS_READ = "tasks:read"
SCOPE_TASKS_WRITE = "tasks:write"
SCOPE_EXECUTIONS_READ = "executions:read"
SCOPE_ADMIN = "admin"

ALL_SCOPES = frozenset(
    {
        SCOPE_AGENTS_READ,
        SCOPE_AGENTS_WRITE,
        SCOPE_TASKS_READ,
        SCOPE_TASKS_WRITE,
        SCOPE_EXECUTIONS_READ,
        SCOPE_ADMIN,
    }
)


def hash_token(raw_token: str) -> str:
    """Return the lowercase SHA-256 hex digest of a bearer token."""
    if not isinstance(raw_token, str) or not raw_token or raw_token != raw_token.strip():
        raise ValueError("token must be a non-empty string without surrounding whitespace")
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ApiToken:
    """Stored hashed bearer token definition with principal identity and scopes."""

    actor_id: str
    token_sha256: str
    scopes: frozenset[str]

    def __post_init__(self) -> None:
        if not isinstance(self.actor_id, str) or not self.actor_id.strip():
            raise ValueError("actor_id must be a non-empty string")
        if (
            not isinstance(self.token_sha256, str)
            or len(self.token_sha256) != 64
            or not all(ch in "0123456789abcdef" for ch in self.token_sha256)
        ):
            raise ValueError("token_sha256 must be a lowercase 64-char SHA-256 hex digest")
        unknown = set(self.scopes) - ALL_SCOPES
        if unknown:
            raise ValueError(f"unknown API scopes: {sorted(unknown)}")


@dataclass(frozen=True, slots=True)
class ApiPrincipal:
    """Authenticated caller identity resolved from a validated bearer token."""

    actor_id: str
    scopes: frozenset[str]

    def has_scope(self, scope: str) -> bool:
        """Return True if the principal holds the scope directly or via admin."""
        return SCOPE_ADMIN in self.scopes or scope in self.scopes


class TokenRegistry:
    """Immutable, fail-closed registry of hashed API bearer tokens."""

    def __init__(self, tokens: Iterable[ApiToken] = ()) -> None:
        self._tokens: tuple[ApiToken, ...] = tuple(tokens)

    def register(self, token: ApiToken) -> None:
        """Add or replace a hashed API bearer token in the registry."""
        self._tokens = tuple(
            e for e in self._tokens if e.token_sha256 != token.token_sha256
        ) + (token,)

    def revoke(self, token_sha256: str) -> bool:
        """Remove a hashed API bearer token immediately; return True if removed."""
        before = len(self._tokens)
        self._tokens = tuple(e for e in self._tokens if e.token_sha256 != token_sha256)
        return len(self._tokens) < before

    def authenticate(self, raw_token: str) -> ApiPrincipal | None:
        """Verify a bearer token in constant time; return None on any mismatch."""
        if not isinstance(raw_token, str) or not raw_token or raw_token != raw_token.strip():
            return None
        candidate_digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        matched: ApiToken | None = None
        for entry in self._tokens:
            if hmac.compare_digest(candidate_digest, entry.token_sha256):
                matched = entry
        if matched is None:
            return None
        return ApiPrincipal(actor_id=matched.actor_id, scopes=matched.scopes)


def _record_auth_denial(
    request: Request,
    *,
    actor_id: str,
    reason: str,
) -> None:
    audit_log: AuditLog | None = getattr(request.app.state, "audit_log", None)
    if audit_log is None:
        return
    try:
        audit_log.append(
            event_type=AuditEventType.PERMISSION_DENIAL,
            occurred_at=datetime.now(UTC),
            actor_id=actor_id,
            action=f"{request.method} {request.url.path}",
            outcome=AuditOutcome.DENIED,
            reason=reason,
        )
    except Exception:
        # Never allow audit capacity/formatting errors to turn a denial into a 500 or bypass.
        return


def _extract_bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization")
    if not header:
        return None
    parts = header.split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def get_current_principal(request: Request) -> ApiPrincipal:
    """Authenticate the incoming request via Authorization: Bearer <token>."""
    raw_token = _extract_bearer_token(request)
    if raw_token is None:
        _record_auth_denial(request, actor_id="anonymous", reason="token_missing")
        raise ApiError(
            status_code=401,
            code="unauthorized",
            message="Valid bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    registry: TokenRegistry = getattr(request.app.state, "token_registry", TokenRegistry())
    principal = registry.authenticate(raw_token)
    if principal is None:
        _record_auth_denial(request, actor_id="anonymous", reason="token_invalid")
        raise ApiError(
            status_code=401,
            code="unauthorized",
            message="Valid bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return principal


def require_scope(scope: str) -> Callable[..., ApiPrincipal]:
    """Build a FastAPI dependency that enforces one required API permission scope."""
    if scope not in ALL_SCOPES:
        raise ValueError(f"unknown required scope: {scope}")

    def _dependency(
        request: Request,
        principal: Annotated[ApiPrincipal, Depends(get_current_principal)],
    ) -> ApiPrincipal:
        if not principal.has_scope(scope):
            _record_auth_denial(
                request,
                actor_id=principal.actor_id,
                reason=f"scope_missing:{scope}",
            )
            raise ApiError(
                status_code=403,
                code="forbidden",
                message="Insufficient permissions for this operation.",
            )
        return principal

    return _dependency
