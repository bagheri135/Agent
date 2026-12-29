"""Structured JSON logging and Correlation ID propagation (p8-logs).

All formatted log records emit a single JSON object per line and pass text and
structured fields through ``agent.secrets`` redaction so credentials, bearer
tokens, and sensitive key/value pairs do not leak into logs.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from collections import deque
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any

from agent.secrets import REDACTED, is_secret_key_name, redact

CORRELATION_ID_HEADER = "X-Correlation-ID"
_MAX_CORRELATION_ID_LEN = 128
_CORRELATION_ID_RE = re.compile(r"^[A-Za-z0-9._:-]+$")

_correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)

_STANDARD_LOG_RECORD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "correlation_id",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
        "event",
    }
)


def generate_correlation_id() -> str:
    """Return a new correlation identifier."""
    return f"cid-{uuid.uuid4().hex}"


def normalize_correlation_id(raw: str | None) -> str:
    """Validate an incoming correlation ID or generate a fresh one."""
    if not isinstance(raw, str):
        return generate_correlation_id()
    candidate = raw.strip()
    if (
        not candidate
        or len(candidate) > _MAX_CORRELATION_ID_LEN
        or not _CORRELATION_ID_RE.fullmatch(candidate)
    ):
        return generate_correlation_id()
    return candidate


def get_correlation_id() -> str | None:
    """Return the active correlation ID for the current execution context."""
    return _correlation_id_var.get()


def set_correlation_id(correlation_id: str | None) -> Token[str | None]:
    """Bind a correlation ID into the current execution context."""
    normalized = normalize_correlation_id(correlation_id) if correlation_id is not None else None
    return _correlation_id_var.set(normalized)


def reset_correlation_id(token: Token[str | None]) -> None:
    """Restore the previous correlation ID context value."""
    _correlation_id_var.reset(token)


@contextmanager
def correlation_scope(correlation_id: str | None = None) -> Generator[str, None, None]:
    """Context manager that binds a normalized correlation ID for its block."""
    cid = normalize_correlation_id(correlation_id)
    token = _correlation_id_var.set(cid)
    try:
        yield cid
    finally:
        _correlation_id_var.reset(token)


def redact_value(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact sensitive keys and secret-like strings."""
    if _depth > 6:
        return "[TRUNCATED]"
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, Mapping):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            key_str = str(key)
            if is_secret_key_name(key_str):
                cleaned[key_str] = REDACTED
            else:
                cleaned[key_str] = redact_value(item, _depth=_depth + 1)
        return cleaned
    if isinstance(value, list | tuple):
        return [redact_value(item, _depth=_depth + 1) for item in value]
    return redact(str(value))


class CorrelationIdFilter(logging.Filter):
    """Attach the active correlation ID to every emitted LogRecord."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "correlation_id", None):
            record.correlation_id = get_correlation_id()
        return True


class StructuredJsonFormatter(logging.Formatter):
    """Render LogRecord instances as redacted, single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=UTC).isoformat()
        payload: dict[str, Any] = {
            "timestamp": timestamp,
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
            "correlation_id": getattr(record, "correlation_id", None) or get_correlation_id(),
        }
        event = getattr(record, "event", None)
        if isinstance(event, str) and event:
            payload["event"] = redact(event)

        extra: dict[str, Any] = {}
        for key, value in record.__dict__.items():
            if key in _STANDARD_LOG_RECORD_ATTRS or key.startswith("_"):
                continue
            if is_secret_key_name(key):
                extra[key] = REDACTED
            else:
                extra[key] = redact_value(value)
        if extra:
            payload["extra"] = extra

        if record.exc_info and record.exc_info[0] is not None:
            exc_type = record.exc_info[0]
            exc_val = record.exc_info[1]
            payload["exception"] = {
                "type": exc_type.__name__,
                "message": redact(str(exc_val)) if exc_val is not None else "",
            }

        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)


class InMemoryJsonLogHandler(logging.Handler):
    """Thread-safe bounded handler that retains recent JSON log lines."""

    def __init__(self, *, maxlen: int = 1000) -> None:
        super().__init__()
        self._records: deque[str] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self.setFormatter(StructuredJsonFormatter())
        self.addFilter(CorrelationIdFilter())

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
        except Exception:  # pragma: no cover - defensive logging guard
            self.handleError(record)
            return
        with self._lock:
            self._records.append(line)

    def lines(self) -> list[str]:
        """Return buffered log lines in chronological order."""
        with self._lock:
            return list(self._records)

    def records(self) -> list[dict[str, Any]]:
        """Return buffered log records parsed from JSON."""
        return [json.loads(line) for line in self.lines()]

    def clear(self) -> None:
        """Clear all buffered log records."""
        with self._lock:
            self._records.clear()


def configure_logging(
    *,
    logger_name: str = "agent",
    level: int | str = logging.INFO,
    handler: logging.Handler | None = None,
) -> logging.Logger:
    """Configure a logger with structured JSON formatting and correlation filter."""
    logger = logging.getLogger(logger_name)
    logger.setLevel(level)
    target = handler if handler is not None else logging.StreamHandler()
    if not isinstance(target.formatter, StructuredJsonFormatter):
        target.setFormatter(StructuredJsonFormatter())
    if not any(isinstance(f, CorrelationIdFilter) for f in target.filters):
        target.addFilter(CorrelationIdFilter())
    if target not in logger.handlers:
        logger.addHandler(target)
    logger.propagate = False
    return logger


class CorrelationIdMiddleware:
    """Pure ASGI middleware for correlation ID propagation and request logging.

    Only records method, route path, status code, duration_ms, and correlation_id.
    Never logs request bodies, query strings, cookies, or authorization headers.
    """

    def __init__(self, app: Any, *, logger: logging.Logger | None = None) -> None:
        self.app = app
        self._logger = logger if logger is not None else logging.getLogger("agent.http")

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        headers = scope.get("headers") or []
        raw_cid: str | None = None
        for key, value in headers:
            if key.lower() == b"x-correlation-id":
                raw_cid = value.decode("latin-1", errors="ignore")
                break

        cid = normalize_correlation_id(raw_cid)
        token = set_correlation_id(cid)
        start = time.perf_counter()
        status_code = 500
        method = str(scope.get("method", ""))
        path = str(scope.get("path", ""))

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status", 500))
                raw_headers = list(message.get("headers") or [])
                header_bytes = CORRELATION_ID_HEADER.lower().encode("latin-1")
                raw_headers = [(k, v) for k, v in raw_headers if k.lower() != header_bytes]
                raw_headers.append((header_bytes, cid.encode("latin-1")))
                message = {**message, "headers": raw_headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 3)
            self._logger.info(
                "%s %s -> %s",
                method,
                path,
                status_code,
                extra={
                    "event": "http.request.completed",
                    "method": method,
                    "path": path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
            fastapi_app = scope.get("app")
            registry = (
                getattr(getattr(fastapi_app, "state", None), "metrics_registry", None)
                if fastapi_app is not None
                else None
            )
            if registry is not None and hasattr(registry, "increment"):
                labels = {"method": method, "status_code": str(status_code)}
                registry.increment("http_requests_total", labels=labels)
                if hasattr(registry, "observe"):
                    registry.observe(
                        "http_request_duration_ms",
                        duration_ms,
                        labels={"method": method},
                    )
            reset_correlation_id(token)
