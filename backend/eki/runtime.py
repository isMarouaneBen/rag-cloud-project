"""Composition root shared by the CLI and the API: settings -> adapters -> services.

Nothing here knows about typer or FastAPI. Failures to assemble a coherent runtime (missing
snapshot, embedder that differs from the one that built the index, dimension mismatch) raise
``RuntimeLoadError`` so each entry point can report them its own way and fail closed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from eki.config import Settings
from eki.domain.models import Answer, Role
from eki.domain.ports import EmbedderPort, LLMPort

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
    llm: LLMPort


def build_runtime(settings: Settings, *, model: Model | None = None) -> Runtime:
    """Load the snapshot and its matching embedder, then build the answer model.

    ``model`` injects the PydanticAI model; tests use it to stay offline.
    """
    from eki.adapters.embeddings import build_embedder
    from eki.adapters.index.faiss_index import FaissIndex, read_manifest
    from eki.adapters.llm.pydantic_ai import PydanticAILLM

    s = settings
    if not (s.index_dir / "manifest.json").exists():
        raise RuntimeLoadError(f"No index at {s.index_dir}. Run `eki ingest` first.")
    index = FaissIndex.load(s.index_dir)
    embedder = build_embedder(s.embedding_model, s.ollama_base_url)
    if read_manifest(s.index_dir).get("embedding_model") != embedder.model_name:
        raise RuntimeLoadError("Embedding model differs from the snapshot. Rebuild the index.")
    if embedder.dims != index.dims:
        raise RuntimeLoadError(f"Embedder dims {embedder.dims} != index dims {index.dims}")

    llm = PydanticAILLM.from_spec(
        s.llm_model,
        ollama_base_url=s.ollama_base_url,
        temperature=s.llm_temperature,
        timeout_s=s.llm_timeout_s,
        max_retries=s.llm_max_retries,
        model=model,
    )
    return Runtime(settings=s, embedder=embedder, index=index, llm=llm)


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
    )
