"""Tests for structured JSON logging and Correlation ID propagation (p8-logs)."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient

from agent.logging_config import (
    CORRELATION_ID_HEADER,
    CorrelationIdMiddleware,
    InMemoryJsonLogHandler,
    configure_logging,
    correlation_scope,
    get_correlation_id,
    normalize_correlation_id,
)
from agent.secrets import REDACTED


def test_normalize_correlation_id_valid_and_invalid() -> None:
    assert normalize_correlation_id("req-123.abc:01") == "req-123.abc:01"
    generated_empty = normalize_correlation_id("")
    assert generated_empty.startswith("cid-")
    assert len(generated_empty) > 8

    generated_crlf = normalize_correlation_id("bad\r\nheader")
    assert generated_crlf.startswith("cid-")
    assert "\n" not in generated_crlf

    generated_long = normalize_correlation_id("a" * 200)
    assert generated_long.startswith("cid-")


def test_correlation_scope_restores_previous_value() -> None:
    assert get_correlation_id() is None
    with correlation_scope("outer-1") as outer:
        assert outer == "outer-1"
        assert get_correlation_id() == "outer-1"
        with correlation_scope("inner-2") as inner:
            assert inner == "inner-2"
            assert get_correlation_id() == "inner-2"
        assert get_correlation_id() == "outer-1"
    assert get_correlation_id() is None


def test_structured_json_formatter_redacts_secrets() -> None:
    handler = InMemoryJsonLogHandler()
    logger = configure_logging(logger_name="agent.test.redact", level=logging.INFO, handler=handler)
    try:
        with correlation_scope("req-redact-1"):
            logger.info(
                "calling upstream with token=%s",
                "sk-super-secret-value-1234567890",
                extra={
                    "event": "upstream.call",
                    "api_key": "plain-secret-key",
                    "nested": {
                        "password": "my-password",
                        "authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig",
                        "safe": "hello",
                    },
                },
            )
    finally:
        logger.removeHandler(handler)

    records = handler.records()
    assert len(records) == 1
    entry = records[0]
    assert entry["level"] == "INFO"
    assert entry["logger"] == "agent.test.redact"
    assert entry["correlation_id"] == "req-redact-1"
    assert entry["event"] == "upstream.call"
    assert "sk-super-secret-value-1234567890" not in entry["message"]
    assert entry["extra"]["api_key"] == REDACTED
    assert entry["extra"]["nested"]["password"] == REDACTED
    assert entry["extra"]["nested"]["authorization"] == REDACTED
    assert entry["extra"]["nested"]["safe"] == "hello"


def test_correlation_id_middleware_propagates_and_logs_safely() -> None:
    handler = InMemoryJsonLogHandler()
    logger = configure_logging(logger_name="agent.test.http", level=logging.INFO, handler=handler)
    app = FastAPI()
    app.add_middleware(CorrelationIdMiddleware, logger=logger)

    @app.get("/ping")
    async def ping() -> dict[str, str | None]:
        return {"cid": get_correlation_id()}

    try:
        with TestClient(app) as client:
            res = client.get(
                "/ping?api_key=leak-me",
                headers={
                    CORRELATION_ID_HEADER: "trace-42",
                    "Authorization": "Bearer super-secret-bearer",
                },
            )
            assert res.status_code == 200
            assert res.headers[CORRELATION_ID_HEADER] == "trace-42"
            assert res.json() == {"cid": "trace-42"}

            res_auto = client.get("/ping")
            assert res_auto.status_code == 200
            auto_cid = res_auto.headers[CORRELATION_ID_HEADER]
            assert auto_cid.startswith("cid-")
            assert res_auto.json() == {"cid": auto_cid}
    finally:
        logger.removeHandler(handler)

    records = handler.records()
    assert len(records) == 2
    first = records[0]
    assert first["correlation_id"] == "trace-42"
    assert first["event"] == "http.request.completed"
    assert first["extra"]["method"] == "GET"
    assert first["extra"]["path"] == "/ping"
    assert first["extra"]["status_code"] == 200
    assert isinstance(first["extra"]["duration_ms"], float)
    raw_line = handler.lines()[0]
    assert "leak-me" not in raw_line
    assert "super-secret-bearer" not in raw_line
