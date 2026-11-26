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


class HealthResponse(BaseModel):
    status: str = "ok"
    index_version: str
    embedding_model: str
    llm_model: str
    retrieval_mode: str
    chunks_per_scope: dict[str, int]
    frontend: bool


class ErrorResponse(BaseModel):
    error: str
    detail: str
    trace_id: str
