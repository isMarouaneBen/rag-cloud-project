"""Controlled errors: every failure is an `ErrorResponse` with a trace_id and no internals.

FastAPI's default 422 for invalid bodies is remapped to 400 (cahier §11.1). Unhandled exceptions
are turned into a 500 by the trace middleware (see middleware.py), which also logs them.
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from eki.api.schemas import ErrorResponse


class ApiError(Exception):
    def __init__(
        self, status_code: int, error: str, detail: str, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.error = error
        self.detail = detail
        self.headers = headers or {}


def trace_id_of(request: Request) -> str:
    return getattr(request.state, "trace_id", "-")


def error_response(
    request: Request,
    status_code: int,
    error: str,
    detail: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(error=error, detail=detail, trace_id=trace_id_of(request))
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(),
        headers={**(headers or {}), "X-Trace-Id": body.trace_id},
    )


_HTTP_LABELS = {
    400: "bad_request",
    404: "not_found",
    405: "method_not_allowed",
    411: "length_required",
}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return error_response(request, exc.status_code, exc.error, exc.detail, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        # First message only, never the offending input (it may contain the question).
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        detail = f"{where}: {first.get('msg', 'invalid request')}" if where else "invalid request"
        return error_response(request, 400, "validation_error", detail)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        label = _HTTP_LABELS.get(exc.status_code, "http_error")
        detail = exc.detail if isinstance(exc.detail, str) else label
        return error_response(request, exc.status_code, label, detail)
