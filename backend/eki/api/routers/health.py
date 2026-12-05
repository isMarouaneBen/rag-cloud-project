"""Probes. /health/live: the process is up. /health/ready (and /health): it can serve queries.

Both are unauthenticated, so they disclose nothing about models, index or versions: an
authenticated user gets those from GET /api/release.
"""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from eki.api.schemas import HealthResponse, LiveResponse
from eki.domain.models import Scope

router = APIRouter()


@router.get("/health/live", response_model=LiveResponse)
async def live() -> LiveResponse:
    return LiveResponse()


@router.get("/health/ready", response_model=HealthResponse, responses={503: {}})
@router.get("/health", response_model=HealthResponse, responses={503: {}})
async def ready(request: Request):
    rt = getattr(request.app.state, "runtime", None)
    frontend = bool(request.app.state.frontend_mounted)
    if rt is None or sum(rt.index.count(scope) for scope in Scope) == 0:
        body = HealthResponse(status="not_ready", frontend=frontend)
        return JSONResponse(status_code=503, content=body.model_dump())
    return HealthResponse(frontend=frontend)
