"""Trace id on every request/response, body size limit, security headers, last-resort 500."""

import logging
import re
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from eki.api.errors import error_response

logger = logging.getLogger("eki.api")
_TRACE_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_BODY_METHODS = {"POST", "PUT", "PATCH"}

# The React build only loads same-origin scripts and styles (no inline code, no CDN).
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
# Swagger UI loads its assets from a CDN with inline scripts: no CSP there (docs are off in prod).
_DOCS_PATHS = ("/docs", "/openapi.json")


def _secure(response, path: str, docs_enabled: bool):
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if not (docs_enabled and path.startswith(_DOCS_PATHS)):
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
    return response


def register_middleware(app: FastAPI, *, max_body_bytes: int, docs_enabled: bool = False) -> None:
    @app.middleware("http")
    async def trace_and_guard(request: Request, call_next):
        incoming = request.headers.get("x-trace-id", "")
        trace_id = incoming if _TRACE_ID.match(incoming) else uuid.uuid4().hex[:12]
        request.state.trace_id = trace_id
        started = time.perf_counter()

        if request.method in _BODY_METHODS:
            length = request.headers.get("content-length")
            if length is None:
                response = error_response(request, 411, "length_required", "Content-Length requis.")
                return _secure(response, request.url.path, docs_enabled)
            if not length.isdigit() or int(length) > max_body_bytes:
                response = error_response(
                    request, 413, "payload_too_large", "Corps trop volumineux."
                )
                return _secure(response, request.url.path, docs_enabled)

        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 - the only place a traceback is allowed to be seen: the log
            logger.exception(
                "request failed", extra={"trace_id": trace_id, "path": request.url.path}
            )
            _access_log(request, 500, started, trace_id)
            response = error_response(request, 500, "internal_error", "Erreur interne.")
            return _secure(response, request.url.path, docs_enabled)
        _access_log(request, response.status_code, started, trace_id)
        if isinstance(response, JSONResponse) or "x-trace-id" not in response.headers:
            response.headers["X-Trace-Id"] = trace_id
        return _secure(response, request.url.path, docs_enabled)


def _access_log(request: Request, status: int, started: float, trace_id: str) -> None:
    """One structured line per request: never the body, the query string or the question."""
    logger.info(
        "request",
        extra={
            "trace_id": trace_id,
            "method": request.method,
            "path": request.url.path,
            "status": status,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        },
    )
