"""GET /api/release: what this instance serves, for signed-in users only."""

from fastapi import APIRouter, Depends, Request

from eki.api.auth import TokenClaims, get_current_user
from eki.api.schemas import ErrorResponse, ReleaseResponse
from eki.domain.models import Scope
from eki.release import prompt_version
from eki.runtime import Runtime

router = APIRouter()


@router.get(
    "/api/release",
    response_model=ReleaseResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)
async def release(request: Request, _: TokenClaims = Depends(get_current_user)) -> ReleaseResponse:
    rt: Runtime = request.app.state.runtime
    s = rt.settings
    return ReleaseResponse(
        experiment=s.experiment,
        index_version=rt.index.index_version,
        snapshot_sha256=rt.index.snapshot_sha256,
        chunks_per_scope={scope.value: rt.index.count(scope) for scope in Scope},
        embedding_model=s.embedding_model,
        llm_model=s.llm_model,
        served_model=getattr(rt.llm, "served_model", None),
        retrieval_mode=s.retrieval.mode,
        prompt_style=s.prompt_style,
        prompt_version=prompt_version(),
        release=rt.release,
    )
