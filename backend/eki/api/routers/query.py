import asyncio
import math

from fastapi import APIRouter, Depends, Request

from eki.api.auth import TokenClaims, get_api_settings, get_current_user
from eki.api.errors import ApiError
from eki.api.schemas import ErrorResponse, QueryRequest
from eki.api.settings import ApiSettings
from eki.domain.models import Answer
from eki.runtime import Runtime, answer

router = APIRouter()


@router.post(
    "/api/query",
    response_model=Answer,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
)
async def query(
    body: QueryRequest,
    request: Request,
    user: TokenClaims = Depends(get_current_user),
    settings: ApiSettings = Depends(get_api_settings),
) -> Answer:
    rt: Runtime = request.app.state.runtime
    retry_after = request.app.state.query_limiter.hit(user.sub)
    if retry_after is not None:
        raise ApiError(
            429,
            "rate_limited",
            "Trop de requêtes, réessayez dans un instant.",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )
    if len(body.question) > rt.settings.retrieval.max_query_chars:
        raise ApiError(400, "validation_error", "question: trop longue")
    try:
        # The role comes from the verified token only; the body cannot carry one.
        return await asyncio.wait_for(
            answer(rt, body.question, user.role, trace_id=request.state.trace_id),
            settings.api_request_timeout_s,
        )
    except TimeoutError as exc:
        raise ApiError(504, "timeout", "Le traitement a dépassé le délai autorisé.") from exc
