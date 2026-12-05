"""Composition root shared by the CLI and the API: settings -> adapters -> services.

Nothing here knows about typer or FastAPI. Failures to assemble a coherent runtime (missing
snapshot, embedder that differs from the one that built the index, dimension mismatch) raise
``RuntimeLoadError`` so each entry point can report them its own way and fail closed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from eki.config import Settings, settings_from_yaml
from eki.domain.models import Answer, Role, Scope
from eki.domain.ports import (
    EmbedderPort,
    LexicalIndexPort,
    LLMPort,
    QueryRewriterPort,
    RerankerPort,
)

if TYPE_CHECKING:
    from pydantic_ai.models import Model

    from eki.adapters.index.faiss_index import FaissIndex


class RuntimeLoadError(RuntimeError):
    """The configured snapshot and providers cannot be assembled into a usable runtime."""


@dataclass
class Runtime:
    settings: Settings
    embedder: EmbedderPort
    index: FaissIndex
    lexical: LexicalIndexPort | None
    llm: LLMPort
    rewriter: QueryRewriterPort | None
    reranker: RerankerPort | None
    release: dict[str, Any] | None = None  # release.json of a gated image, None otherwise


def load_settings(config: str | None, providers: str | None = None, **overrides: Any) -> Settings:
    """Experiment YAML + provider profile + env, exactly like the CLI options do."""
    overrides = {k: v for k, v in overrides.items() if v is not None}
    if config:
        return settings_from_yaml(config, providers=providers, **overrides)
    if providers:
        # A provider profile alone is not an experiment.
        return settings_from_yaml(providers, **{"experiment": None, **overrides})
    return Settings(**overrides)


def build_runtime(settings: Settings, *, model: Model | None = None) -> Runtime:
    """Load the snapshot, build the embedder, the lexical index and the three LLM stages.

    ``model`` injects one PydanticAI model into every LLM stage; tests use it to stay offline.
    """
    from eki.adapters.embeddings import build_embedder
    from eki.adapters.index.faiss_index import FaissIndex, read_manifest
    from eki.adapters.llm.pydantic_ai import PydanticAILLM
    from eki.adapters.llm.retrieval import LLMQueryRewriter, LLMReranker
    from eki.release import check_release, read_release

    s = settings
    if not (s.index_dir / "manifest.json").exists():
        raise RuntimeLoadError(f"No index at {s.index_dir}. Run `eki ingest` first.")
    index = FaissIndex.load(s.index_dir)
    embedder = build_embedder(s.embedding_model, s.ollama_base_url, s.openai_base_url)
    if read_manifest(s.index_dir).get("embedding_model") != embedder.model_name:
        raise RuntimeLoadError("Embedding model differs from the snapshot. Rebuild the index.")
    if embedder.dims != index.dims:
        raise RuntimeLoadError(f"Embedder dims {embedder.dims} != index dims {index.dims}")
    release = read_release(s.index_dir)
    if release is not None:
        problems = check_release(release, s, index.snapshot_sha256)
        if problems:
            raise RuntimeLoadError("Not the gated release: " + "; ".join(problems))

    lexical: LexicalIndexPort | None = None
    if s.retrieval.mode == "hybrid":
        from eki.adapters.index.bm25 import Bm25Index

        lexical = Bm25Index(index.chunks(set(Scope)), index.index_version)

    def stage_llm(spec: str | None, timeout_s: float, max_tokens: int) -> PydanticAILLM:
        return PydanticAILLM.from_spec(
            spec or s.llm_model,
            ollama_base_url=s.ollama_base_url,
            openai_base_url=s.openai_base_url,
            temperature=0,
            timeout_s=timeout_s,
            max_retries=0,
            max_tokens=max_tokens,
            model=model,
        )

    llm = PydanticAILLM.from_spec(
        s.llm_model,
        ollama_base_url=s.ollama_base_url,
        openai_base_url=s.openai_base_url,
        temperature=s.llm_temperature,
        timeout_s=s.llm_timeout_s,
        max_retries=s.llm_max_retries,
        model=model,
    )
    rewriter = (
        LLMQueryRewriter(stage_llm(s.rewrite_model, s.retrieval.rewrite_timeout_s, 512))
        if s.retrieval.rewrite and s.retrieval.mode == "hybrid"
        else None
    )
    reranker = (
        LLMReranker(stage_llm(s.rerank_model, s.retrieval.rerank_timeout_s, 1024))
        if s.retrieval.rerank
        else None
    )
    return Runtime(
        settings=s,
        embedder=embedder,
        index=index,
        lexical=lexical,
        llm=llm,
        rewriter=rewriter,
        reranker=reranker,
        release=release,
    )


async def answer(
    runtime: Runtime, question: str, role: Role, *, trace_id: str | None = None
) -> Answer:
    """Run the QA use case with the runtime's configuration. The role must already be trusted."""
    from eki.domain.services.qa import answer_question

    s = runtime.settings
    return await answer_question(
        question,
        role,
        embedder=runtime.embedder,
        index=runtime.index,
        llm=runtime.llm,
        top_k=s.top_k,
        min_score=s.min_score,
        prompt_style=s.prompt_style,
        trace_id=trace_id,
        lexical=runtime.lexical,
        rewriter=runtime.rewriter,
        reranker=runtime.reranker,
        retrieval_options=s.retrieval,
    )
