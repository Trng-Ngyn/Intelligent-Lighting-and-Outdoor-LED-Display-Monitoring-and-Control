"""Shared HTTP runtime hardening: CORS, X-Correlation-Id propagation, and structured error handlers."""

from __future__ import annotations

import logging
import os
from uuid import uuid4

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

LOG = logging.getLogger(__name__)

DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
)

ALLOWED_CORS_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
ALLOWED_CORS_HEADERS = [
    "Authorization",
    "Content-Type",
    "Idempotency-Key",
    "X-Tenant-Id",
    "X-Site-Id",
    "X-MFA-Code",
    "X-Correlation-Id",
]


def configured_cors_origins() -> list[str]:
    raw = os.getenv("CORS_ALLOW_ORIGINS", "").strip()
    if not raw:
        return list(DEFAULT_CORS_ORIGINS)
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return origins or list(DEFAULT_CORS_ORIGINS)


def _extract_correlation_id(scope: dict) -> str:
    for key, value in scope.get("headers") or ():
        if key.lower() == b"x-correlation-id":
            cleaned = value.decode("latin-1", errors="ignore").strip()
            if cleaned:
                return cleaned[:64]
    return str(uuid4())


def _classify_exception(exc: Exception) -> tuple[int, str, str]:
    """Map infrastructure/database exceptions to safe, predictable HTTP status codes."""
    name = type(exc).__name__
    pgcode = getattr(exc, "sqlstate", None) or getattr(getattr(exc, "orig", None), "sqlstate", None)

    if pgcode == "23505" or name == "UniqueViolation":
        return 409, "CONFLICT", "Dữ liệu bị xung đột hoặc yêu cầu đã được xử lý trước đó"
    if (
        pgcode in {"22P02", "22003", "22007", "22008", "23502", "23503", "23514"}
        or name in {
            "CheckViolation",
            "InvalidTextRepresentation",
            "NotNullViolation",
            "ForeignKeyViolation",
            "DataError",
            "NumericValueOutOfRange",
            "InvalidDatetimeFormat",
        }
    ):
        return 422, "VALIDATION_ERROR", "Dữ liệu đầu vào không hợp lệ theo ràng buộc nghiệp vụ"
    if (
        (isinstance(pgcode, str) and pgcode.startswith(("08", "53", "57")))
        or name in {"OperationalError", "InterfaceError", "DatabaseError", "SQLAlchemyError"}
        or isinstance(exc, (TimeoutError, ConnectionError))
    ):
        return 503, "SERVICE_UNAVAILABLE", "Hệ thống cơ sở dữ liệu tạm thời không sẵn sàng; vui lòng thử lại"
    return 500, "INTERNAL_ERROR", "Đã xảy ra lỗi hệ thống không mong muốn; vui lòng gửi X-Correlation-Id cho Backend"


class CorrelationAndErrorMiddleware:
    """Pure ASGI middleware that propagates X-Correlation-Id and converts unhandled errors to JSON."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        cid = _extract_correlation_id(scope)
        scope.setdefault("state", {})["correlation_id"] = cid
        response_started = False

        async def send_with_cid(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                headers = list(message.get("headers") or [])
                if not any(k.lower() == b"x-correlation-id" for k, _ in headers):
                    headers.append((b"x-correlation-id", cid.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_cid)
        except Exception as exc:
            if response_started:
                raise
            status_code, code, message = _classify_exception(exc)
            path = scope.get("path", "")
            if status_code >= 500 and code == "INTERNAL_ERROR":
                LOG.exception("Unhandled API exception correlation_id=%s path=%s", cid, path)
            else:
                LOG.warning(
                    "Handled database/constraint exception status=%s code=%s correlation_id=%s path=%s exc=%s",
                    status_code,
                    code,
                    cid,
                    path,
                    type(exc).__name__,
                )
            response = JSONResponse(
                status_code=status_code,
                content={
                    "code": code,
                    "message": message,
                    "detail": message,
                    "correlation_id": cid,
                },
                headers={"X-Correlation-Id": cid},
            )
            await response(scope, receive, send)


def install_runtime_middleware(app: FastAPI) -> None:
    """Attach inner correlation/error middleware and outer CORS middleware."""
    # Starlette executes middleware in reverse add order: CORS runs outermost so even
    # 409/422/503 JSON error responses always carry Access-Control-Allow-Origin headers.
    app.add_middleware(CorrelationAndErrorMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=configured_cors_origins(),
        allow_credentials=True,
        allow_methods=ALLOWED_CORS_METHODS,
        allow_headers=ALLOWED_CORS_HEADERS,
        expose_headers=["X-Correlation-Id"],
    )
