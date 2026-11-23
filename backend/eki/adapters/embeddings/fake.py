"""Deterministic embedder for tests: hashed bag-of-words, L2-normalised.

Texts sharing words get a positive cosine similarity, so retrieval tests are meaningful
without any model server.
"""

import hashlib
import math
import re
from collections.abc import Sequence

_TOKEN = re.compile(r"\w+", re.UNICODE)


class FakeEmbedder:
    model_name = "fake:hashed-bow"

    def __init__(self, dims: int = 64) -> None:
        self.dims = dims

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def _one(self, text: str) -> list[float]:
        vec = [0.0] * self.dims
        for tok in _TOKEN.findall(text.lower()):
            h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=4).digest(), "big")
            vec[h % self.dims] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]
