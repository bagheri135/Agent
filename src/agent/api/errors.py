"""Standard API error envelope, headers, and exception handlers (ADR 0022)."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

API_VERSION = "1"
API_VERSION_HEADER = "X-API-Version"
REQUEST_ID_HEADER = "X-Request-ID"


class ApiError(Exception):
    """Structured API error rendered into the standard JSON envelope."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}
        self.headers = headers or {}


def get_request_id(request: Request) -> str:
    """Return the active request ID attached by middleware, generating one if absent."""
    existing = getattr(request.state, "request_id", None)
    if isinstance(existing, str) and existing:
        return existing
    generated = f"req-{uuid4().hex}"
    request.state.request_id = generated
    return generated


def error_response(
    *,
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a JSONResponse conforming to the ADR 0022 error envelope."""
    request_id = get_request_id(request)
    response_headers = {
        API_VERSION_HEADER: API_VERSION,
        REQUEST_ID_HEADER: request_id,
    }
    if headers:
        response_headers.update(headers)
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
            },
            "request_id": request_id,
        },
        headers=response_headers,
    )


def register_error_handlers(app: FastAPI) -> None:
    """Install uniform exception handlers and version/request-id middleware."""

    @app.middleware("http")
    async def _attach_standard_headers(request: Request, call_next: Any) -> Any:
        incoming = request.headers.get(REQUEST_ID_HEADER, "").strip()
        request.state.request_id = (
            incoming if incoming and len(incoming) <= 128 else f"req-{uuid4().hex}"
        )
        response = await call_next(request)
        response.headers[API_VERSION_HEADER] = API_VERSION
        response.headers[REQUEST_ID_HEADER] = request.state.request_id
        return response

    @app.exception_handler(ApiError)
    async def _handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return error_response(
            request=request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "type": str(err.get("type", "invalid")),
                "msg": str(err.get("msg", "Invalid value.")),
            }
            for err in exc.errors()
        ]
        return error_response(
            request=request,
            status_code=422,
            code="validation_error",
            message="Request validation failed.",
            details={"errors": errors},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code_map = {
            400: "bad_request",
            401: "unauthorized",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
            409: "conflict",
        }
        return error_response(
            request=request,
            status_code=exc.status_code,
            code=code_map.get(exc.status_code, "http_error"),
            message=str(exc.detail) if exc.detail else "Request failed.",
            headers=dict(exc.headers) if exc.headers else None,
        )
