"""Retrieval use case: the role decides the scopes, the index is only asked for those scopes.

This is the server-side filter required by §4.3: a display filter after generation is not enough.
"""

from eki.domain.acl import allowed_scopes
from eki.domain.models import Role, ScoredChunk
from eki.domain.ports import EmbedderPort, VectorIndexPort


def retrieve(
    question: str,
    role: Role,
    *,
    embedder: EmbedderPort,
    index: VectorIndexPort,
    k: int,
) -> list[ScoredChunk]:
    scopes = allowed_scopes(role)
    if not scopes or not question.strip():
        return []
    vector = embedder.embed([question])[0]
    hits = index.search(vector, scopes, k)
    # Defensive invariant: never return a chunk outside the allowed scopes, whatever the index did.
    return [h for h in hits if h.chunk.scope in scopes]
