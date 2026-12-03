"""Trace id on every request/response, body size limit, last-resort 500 without internals."""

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


def register_middleware(app: FastAPI, *, max_body_bytes: int) -> None:
    @app.middleware("http")
    async def trace_and_guard(request: Request, call_next):
        incoming = request.headers.get("x-trace-id", "")
        trace_id = incoming if _TRACE_ID.match(incoming) else uuid.uuid4().hex[:12]
        request.state.trace_id = trace_id
        started = time.perf_counter()

        if request.method in _BODY_METHODS:
            length = request.headers.get("content-length")
            if length is None:
                return error_response(request, 411, "length_required", "Content-Length requis.")
            if not length.isdigit() or int(length) > max_body_bytes:
                return error_response(request, 413, "payload_too_large", "Corps trop volumineux.")

        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 - the only place a traceback is allowed to be seen: the log
            logger.exception(
                "request failed", extra={"trace_id": trace_id, "path": request.url.path}
            )
            _access_log(request, 500, started, trace_id)
            return error_response(request, 500, "internal_error", "Erreur interne.")
        _access_log(request, response.status_code, started, trace_id)
        if isinstance(response, JSONResponse) or "x-trace-id" not in response.headers:
            response.headers["X-Trace-Id"] = trace_id
        return response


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
