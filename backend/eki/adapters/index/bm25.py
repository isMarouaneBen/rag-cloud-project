"""In-memory BM25 inverted index, built from the same snapshot as FAISS.

Scoring statistics include only authorized partitions. Accents are folded, identifiers
are kept as whole tokens as well as split parts (e.g. RH-001).
"""

import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Sequence

from eki.domain.models import Chunk, Scope, ScoredChunk


def tokenize(text: str) -> list[str]:
    folded = "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )
    words = re.findall(r"\w+(?:[-.]\w+)*", folded)
    return [
        part
        for word in words
        for part in ([word, *re.split(r"[-.]", word)] if "-" in word or "." in word else [word])
    ]


class Bm25Index:
    def __init__(self, chunks: Sequence[Chunk], index_version: str) -> None:
        self.index_version = index_version
        self._chunks: dict[Scope, dict[str, Chunk]] = defaultdict(dict)
        self._lengths: dict[Scope, dict[str, int]] = defaultdict(dict)
        self._postings: dict[Scope, dict[str, dict[str, int]]] = defaultdict(dict)
        seen: set[str] = set()
        for chunk in chunks:
            if chunk.chunk_id in seen:
                raise ValueError("Duplicate chunk ID in lexical snapshot")
            seen.add(chunk.chunk_id)
            counts = Counter(
                tokenize(f"{chunk.doc_id} {chunk.title} {chunk.page_or_section} {chunk.text}")
            )
            self._chunks[chunk.scope][chunk.chunk_id] = chunk.model_copy(deep=True)
            self._lengths[chunk.scope][chunk.chunk_id] = sum(counts.values())
            for term, count in counts.items():
                self._postings[chunk.scope].setdefault(term, {})[chunk.chunk_id] = count

    def search(self, query: str, scopes: set[Scope], k: int) -> list[ScoredChunk]:
        if k <= 0:
            return []
        scopes = set(scopes)
        n = sum(len(self._chunks.get(s, {})) for s in scopes)
        if not n:
            return []
        total = sum(sum(self._lengths.get(s, {}).values()) for s in scopes)
        avg_length = total / n or 1.0
        scores: dict[tuple[Scope, str], float] = defaultdict(float)
        for term in sorted(set(tokenize(query))):
            df = sum(len(self._postings.get(s, {}).get(term, {})) for s in scopes)
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            for scope in sorted(scopes):
                for cid, tf in self._postings.get(scope, {}).get(term, {}).items():
                    length = self._lengths[scope][cid]
                    scores[(scope, cid)] += (
                        idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * length / avg_length))
                    )
        ranked = sorted(scores, key=lambda key: (-scores[key], key[1]))[:k]
        return [
            ScoredChunk(
                chunk=self._chunks[s][cid].model_copy(deep=True),
                score=scores[(s, cid)],
                score_kind="bm25",
                lexical_score=scores[(s, cid)],
            )
            for s, cid in ranked
        ]
