"""Shared HTTP runtime hardening: CORS, X-Correlation-Id propagation, and structured error handlers."""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

LOG = logging.getLogger(__name__)


class ApiMetricsTracker:
    """Thread-safe in-process HTTP response & 5xx error tracker exported on /metrics."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_monotonic = time.monotonic()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.requests_total = 0
            self.responses_2xx = 0
            self.responses_3xx = 0
            self.responses_4xx = 0
            self.responses_5xx = 0
            self.unhandled_exceptions_total = 0
            self.last_5xx_at: str | None = None
            self.last_5xx_status: int | None = None
            self.last_5xx_path: str | None = None
            self.last_5xx_correlation_id: str | None = None

    def record(
        self,
        status_code: int,
        *,
        path: str,
        correlation_id: str,
        unhandled: bool = False,
    ) -> None:
        with self._lock:
            self.requests_total += 1
            if 200 <= status_code < 300:
                self.responses_2xx += 1
            elif 300 <= status_code < 400:
                self.responses_3xx += 1
            elif 400 <= status_code < 500:
                self.responses_4xx += 1
            elif status_code >= 500:
                self.responses_5xx += 1
                self.last_5xx_at = datetime.now(timezone.utc).isoformat()
                self.last_5xx_status = status_code
                self.last_5xx_path = path
                self.last_5xx_correlation_id = correlation_id
            if unhandled:
                self.unhandled_exceptions_total += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "requests_total": self.requests_total,
                "responses_2xx": self.responses_2xx,
                "responses_3xx": self.responses_3xx,
                "responses_4xx": self.responses_4xx,
                "responses_5xx": self.responses_5xx,
                "unhandled_exceptions_total": self.unhandled_exceptions_total,
                "uptime_seconds": round(max(0.0, time.monotonic() - self._started_monotonic), 3),
                "last_5xx_at": self.last_5xx_at,
                "last_5xx_status": self.last_5xx_status,
                "last_5xx_path": self.last_5xx_path,
                "last_5xx_correlation_id": self.last_5xx_correlation_id,
            }

    def prometheus_lines(self) -> str:
        snap = self.snapshot()
        return (
            "# TYPE pccom_api_uptime_seconds gauge\n"
            f"pccom_api_uptime_seconds {snap['uptime_seconds']}\n"
            "# TYPE pccom_http_requests_total counter\n"
            f"pccom_http_requests_total {snap['requests_total']}\n"
            "# TYPE pccom_http_responses_total counter\n"
            f'pccom_http_responses_total{{status_class="2xx"}} {snap["responses_2xx"]}\n'
            f'pccom_http_responses_total{{status_class="3xx"}} {snap["responses_3xx"]}\n'
            f'pccom_http_responses_total{{status_class="4xx"}} {snap["responses_4xx"]}\n'
            f'pccom_http_responses_total{{status_class="5xx"}} {snap["responses_5xx"]}\n'
            "# TYPE pccom_http_errors_5xx_total counter\n"
            f"pccom_http_errors_5xx_total {snap['responses_5xx']}\n"
            "# TYPE pccom_http_unhandled_exceptions_total counter\n"
            f"pccom_http_unhandled_exceptions_total {snap['unhandled_exceptions_total']}\n"
        )


API_METRICS = ApiMetricsTracker()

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
    mro_names = {cls.__name__ for cls in type(exc).__mro__}
    pgcode = getattr(exc, "sqlstate", None) or getattr(getattr(exc, "orig", None), "sqlstate", None)

    if (
        pgcode in {"23505", "40001", "40P01"}
        or bool(mro_names & {"UniqueViolation", "SerializationFailure", "DeadlockDetected"})
    ):
        return 409, "CONFLICT", "Dữ liệu bị xung đột hoặc yêu cầu đã được xử lý trước đó"
    if (
        pgcode in {"22P02", "22003", "22007", "22008", "23502", "23503", "23514"}
        or bool(mro_names & {
            "CheckViolation",
            "InvalidTextRepresentation",
            "NotNullViolation",
            "ForeignKeyViolation",
            "DataError",
            "NumericValueOutOfRange",
            "InvalidDatetimeFormat",
        })
    ):
        return 422, "VALIDATION_ERROR", "Dữ liệu đầu vào không hợp lệ theo ràng buộc nghiệp vụ"
    if (
        (isinstance(pgcode, str) and pgcode.startswith(("08", "53", "55", "57")))
        or bool(mro_names & {
            "OperationalError",
            "InterfaceError",
            "DatabaseError",
            "SQLAlchemyError",
            "DisconnectionError",
            "PoolTimeout",
        })
        or isinstance(exc, (TimeoutError, ConnectionError))
    ):
        return 503, "SERVICE_UNAVAILABLE", "Hệ thống cơ sở dữ liệu tạm thời không sẵn sàng; vui lòng thử lại"
    return 500, "INTERNAL_ERROR", "Đã xảy ra lỗi hệ thống không mong muốn; vui lòng gửi X-Correlation-Id cho Backend"


class CorrelationAndErrorMiddleware:
    """Pure ASGI middleware that propagates X-Correlation-Id, tracks 5xx metrics, and converts unhandled errors to JSON."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        cid = _extract_correlation_id(scope)
        scope.setdefault("state", {})["correlation_id"] = cid
        path = scope.get("path", "")
        method = scope.get("method", "GET")
        started = time.monotonic()
        response_started = False
        status_seen: int | None = None

        async def send_with_cid(message):
            nonlocal response_started, status_seen
            if message["type"] == "http.response.start":
                response_started = True
                status_seen = int(message.get("status", 200))
                headers = list(message.get("headers") or [])
                if not any(k.lower() == b"x-correlation-id" for k, _ in headers):
                    headers.append((b"x-correlation-id", cid.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_cid)
            if status_seen is not None and (path != "/metrics" or status_seen >= 500):
                API_METRICS.record(status_seen, path=path, correlation_id=cid, unhandled=False)
                if status_seen >= 500:
                    duration_ms = (time.monotonic() - started) * 1000.0
                    LOG.error(
                        "API_5XX status=%s method=%s path=%s duration_ms=%.1f correlation_id=%s",
                        status_seen,
                        method,
                        path,
                        duration_ms,
                        cid,
                    )
        except Exception as exc:
            if response_started:
                raise
            status_code, code, message = _classify_exception(exc)
            duration_ms = (time.monotonic() - started) * 1000.0
            API_METRICS.record(status_code, path=path, correlation_id=cid, unhandled=(status_code >= 500))
            if status_code >= 500 and code == "INTERNAL_ERROR":
                LOG.exception(
                    "API_5XX Unhandled API exception status=%s method=%s path=%s duration_ms=%.1f correlation_id=%s",
                    status_code,
                    method,
                    path,
                    duration_ms,
                    cid,
                )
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
