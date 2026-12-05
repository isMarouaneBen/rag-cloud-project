"""Request/response schemas. The query response is the domain `Answer` (§5.3), not duplicated."""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from eki.domain.models import Role

MAX_QUESTION_CHARS = 2000


class QueryRequest(BaseModel):
    # extra="forbid": a smuggled "role" (or anything else) is a 400, never silently ignored.
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value.strip()


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: Role
    username: str


class LiveResponse(BaseModel):
    """Liveness: the process answers. Never depends on the index or the providers."""

    status: str = "ok"


class HealthResponse(BaseModel):
    """Readiness, public on purpose: no model, index or version detail (see /api/release)."""

    status: str = "ok"
    frontend: bool


class ReleaseResponse(BaseModel):
    """What is actually served, for authenticated users: snapshot, models, prompts, release."""

    experiment: str | None
    index_version: str
    snapshot_sha256: str | None
    chunks_per_scope: dict[str, int]
    embedding_model: str
    llm_model: str
    served_model: str | None
    retrieval_mode: str
    prompt_style: str
    prompt_version: str
    release: dict | None = None  # release.json baked by release.yml, None outside a release


class ErrorResponse(BaseModel):
    error: str
    detail: str
    trace_id: str
