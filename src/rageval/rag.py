"""RAG core: retrieve top-k chunks from Chroma and generate an answer with Ollama.

`answer()` returns the fields RAGAS needs: question, answer, contexts, plus latency.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RagResult:
    question: str
    answer: str
    contexts: list[str] = field(default_factory=list)
    latency_s: float = 0.0
    tokens_out: int = 0


def answer(question: str, config: dict[str, Any]) -> RagResult:
    """Run retrieval + generation for one question."""
    raise NotImplementedError("rag.answer: implemented in week 1 after the corpus decision")
