"""Ports: the interfaces the domain depends on. Adapters implement them."""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from eki.domain.models import Chunk, Scope, ScoredChunk


class LLMPort(Protocol):
    """Text generation. `model_version` identifies provider + model for traces."""

    model_version: str

    async def generate(self, system: str, user: str) -> str: ...


class EmbedderPort(Protocol):
    model_name: str
    dims: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one L2-normalised vector per text."""
        ...


class VectorIndexPort(Protocol):
    """One logical index made of one physical index per scope."""

    index_version: str

    def add(
        self, scope: Scope, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]
    ) -> None: ...

    def search(self, vector: Sequence[float], scopes: set[Scope], k: int) -> list[ScoredChunk]:
        """Search ONLY the given scopes. Scopes without an index are ignored."""
        ...

    def count(self, scope: Scope) -> int: ...


class DocumentParserPort(Protocol):
    extensions: tuple[str, ...]

    def parse(self, path: Path) -> list[tuple[str, str]]:
        """Return (page_or_section, text) pairs in reading order."""
        ...


class LexicalIndexPort(Protocol):
    index_version: str

    def search(self, query: str, scopes: set[Scope], k: int) -> list[ScoredChunk]: ...


class QueryRewriterPort(Protocol):
    async def rewrite(self, question: str, limit: int) -> list[str]: ...


class RerankerPort(Protocol):
    async def rerank(self, question: str, hits: list[ScoredChunk]) -> dict[str, int]:
        """Return only supplied chunk IDs with relevance grades 0..3."""
        ...
