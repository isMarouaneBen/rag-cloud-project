from fastapi import APIRouter, Request

from eki.api.schemas import HealthResponse
from eki.domain.models import Scope
from eki.runtime import Runtime

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    rt: Runtime = request.app.state.runtime
    return HealthResponse(
        index_version=rt.index.index_version,
        embedding_model=rt.settings.embedding_model,
        llm_model=rt.settings.llm_model,
        retrieval_mode=rt.settings.retrieval.mode,
        chunks_per_scope={scope.value: rt.index.count(scope) for scope in Scope},
        frontend=bool(request.app.state.frontend_mounted),
    )
