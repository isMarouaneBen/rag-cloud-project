import asyncio
import logging
import math

from fastapi import APIRouter, Depends, Request

from eki.api.auth import TokenClaims, get_api_settings, get_current_user
from eki.api.errors import ApiError
from eki.api.schemas import ErrorResponse, QueryRequest
from eki.api.settings import ApiSettings
from eki.domain.eval_metrics import TokenUsage, estimate_cost_usd
from eki.domain.models import Answer
from eki.runtime import Runtime, answer

router = APIRouter()
logger = logging.getLogger("eki.api")


def answer_event(rt: Runtime, ans: Answer, role: str, prompt_version: str) -> dict:
    """Flat, content-free record of one answer: what dashboards and alerts are built on."""
    s = rt.settings
    trace = ans.retrieval_trace
    stages = trace.stage_ms if trace else {}
    prices = {spec: price.model_dump() for spec, price in s.pricing.items()}
    usage = [TokenUsage(s.llm_model, ans.tokens_in, ans.tokens_out)]
    return {
        "trace_id": ans.trace_id,
        "role": role,
        "abstained": ans.abstained,
        "citations": len(ans.citations),
        "fallbacks": ",".join(trace.fallbacks) if trace else "",
        "latency_ms": ans.latency_ms,
        **{
            f"{stage}_ms": stages.get(stage)
            for stage in ("rewrite", "retrieval", "rerank", "generation")
        },
        "tokens_in": ans.tokens_in,
        "tokens_out": ans.tokens_out,
        "cost_usd": estimate_cost_usd(usage, prices),
        "experiment": s.experiment,
        "retrieval_mode": s.retrieval.mode,
        "llm_model": s.llm_model,
        "served_model": getattr(rt.llm, "served_model", None),
        "index_version": ans.index_version,
        "prompt_version": prompt_version,
    }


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
        result = await asyncio.wait_for(
            answer(rt, body.question, user.role, trace_id=request.state.trace_id),
            settings.api_request_timeout_s,
        )
    except TimeoutError as exc:
        logger.warning(
            "answer_timeout", extra={"trace_id": request.state.trace_id, "role": user.role.value}
        )
        raise ApiError(504, "timeout", "Le traitement a dépassé le délai autorisé.") from exc
    logger.info(
        "answer",
        extra=answer_event(rt, result, user.role.value, request.app.state.prompt_version),
    )
    return result
