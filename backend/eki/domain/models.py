"""Domain models (pure pydantic, no infrastructure dependency).

Field names follow the cahier des charges: §4.1 (document metadata) and §5.3 (query answer).
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Scope(StrEnum):
    """Document perimeter. One vector index is built per scope."""

    PUBLIC = "public"
    IT = "it"
    RH = "rh"


class Role(StrEnum):
    """User role carried by the JWT. The backend decides which scopes it unlocks (see acl.py)."""

    IT = "it"
    RH = "rh"
    ADMIN = "admin"


class DocumentMeta(BaseModel):
    """Metadata attached to every indexed document (§4.1)."""

    doc_id: str = Field(description="Stable identifier, never reused (e.g. RH-003).")
    title: str
    scope: Scope
    file_name: str = Field(description="Sanitised file name.")
    source_ref: str = Field(description="Blob URI or versioned path.")
    content_hash: str = Field(description="SHA-256 of the source bytes.")
    ingested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    index_version: str
    n_chunks: int = 0


class Chunk(BaseModel):
    """A segment of a document, the unit stored in the vector index."""

    chunk_id: str
    doc_id: str
    title: str
    scope: Scope
    text: str
    page_or_section: str = Field(description="e.g. 'page 4' or 'section 2.1'.")
    position: int = Field(description="0-based order within the document.")


class ScoredChunk(BaseModel):
    chunk: Chunk
    score: float
    score_kind: Literal["cosine", "bm25", "rrf"] = "cosine"
    dense_score: float | None = None
    lexical_score: float | None = None
    relevance_grade: int | None = None


class RetrievalOptions(BaseModel):
    """Bounded retrieval stages; fusion scores are never treated as confidence."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["dense", "hybrid"] = "hybrid"
    candidate_k: int = Field(default=20, ge=1, le=100)
    rrf_k: int = Field(default=60, ge=1)
    rewrite: bool = True
    max_rewrites: int = Field(default=2, ge=0, le=3)
    rerank: bool = True
    rerank_candidates: int = Field(default=12, ge=1, le=30)
    min_relevance_grade: int = Field(default=2, ge=1, le=3)
    max_query_chars: int = Field(default=2000, ge=1, le=10000)
    max_context_chars: int = Field(default=12000, ge=256, le=60000)
    max_chunks_per_doc: int = Field(default=2, ge=1, le=10)
    rewrite_timeout_s: float = Field(default=4, gt=0, allow_inf_nan=False)
    retrieval_timeout_s: float = Field(default=15, gt=0, allow_inf_nan=False)
    rerank_timeout_s: float = Field(default=8, gt=0, allow_inf_nan=False)
    generation_timeout_s: float = Field(default=30, gt=0, allow_inf_nan=False)


class RetrievalTrace(BaseModel):
    """Operational metadata only: no query text, document contents or credentials."""

    mode: str = "dense"
    query_count: int = 1
    candidates: int = 0
    context_chunks: int = 0
    context_chars: int = 0
    reranked: bool = False
    fallbacks: list[str] = Field(default_factory=list)
    stage_ms: dict[str, int] = Field(default_factory=dict)
    tokens_in: int = 0
    tokens_out: int = 0


class RetrievalResult(BaseModel):
    hits: list[ScoredChunk] = Field(default_factory=list)
    trace: RetrievalTrace = Field(default_factory=RetrievalTrace)


class Citation(BaseModel):
    doc_id: str
    title: str
    page_or_section: str
    excerpt: str


class Answer(BaseModel):
    """Response contract of POST /api/query (§5.3)."""

    answer: str
    citations: list[Citation] = Field(default_factory=list)
    abstained: bool = False
    trace_id: str
    latency_ms: int
    model_version: str
    index_version: str
    retrieved_doc_ids: list[str] = Field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    retrieval_trace: RetrievalTrace | None = None


class IngestionIssue(BaseModel):
    """One excluded or failed input file (§4.2: file, cause, status)."""

    file: str
    cause: str
    status: str = "skipped"


class IngestionReport(BaseModel):
    index_version: str
    documents: list[DocumentMeta] = Field(default_factory=list)
    issues: list[IngestionIssue] = Field(default_factory=list)
    chunks_per_scope: dict[str, int] = Field(default_factory=dict)

    @property
    def n_documents(self) -> int:
        return len(self.documents)
