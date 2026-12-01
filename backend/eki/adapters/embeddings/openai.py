"""Embeddings through the OpenAI API or any OpenAI-compatible /v1/embeddings endpoint.

Dimensions are probed once at start-up, so the same adapter serves text-embedding-3-small
(1536), a local vLLM / LM Studio model or a LiteLLM proxy. Vectors are L2-normalised
(cosine similarity via inner product, as every EmbedderPort must guarantee).
"""

import os
from collections.abc import Sequence

import numpy as np
from openai import OpenAI


class OpenAIEmbedder:
    def __init__(
        self,
        model: str = "text-embedding-3-small",
        *,
        base_url: str | None = None,
        client: OpenAI | None = None,
        batch_size: int = 16,
        timeout_s: float = 60.0,
    ) -> None:
        if not model or batch_size <= 0:
            raise ValueError("model must be nonempty and batch_size must be positive")
        self.model_name = f"openai:{model}"
        self._model = model
        self._batch = batch_size
        if client is None:
            api_key = os.environ.get("OPENAI_API_KEY") or ("not-needed" if base_url else None)
            if api_key is None:
                raise ValueError("Set OPENAI_API_KEY, or openai_base_url for a local server.")
            client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_s, max_retries=2)
        self._client = client
        self.dims = len(self._call(["dimension probe"])[0])

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for start in range(0, len(texts), self._batch):
            out.extend(self._call(list(texts[start : start + self._batch])))
        return out

    def _call(self, batch: list[str]) -> list[list[float]]:
        response = self._client.embeddings.create(
            model=self._model, input=batch, encoding_format="float"
        )
        rows = sorted(response.data, key=lambda row: row.index)
        if [row.index for row in rows] != list(range(len(batch))):
            raise ValueError("Embeddings response has missing or duplicate input indexes")
        arr = np.asarray([row.embedding for row in rows], dtype=np.float32)
        if arr.ndim != 2 or arr.shape[0] != len(batch) or not np.isfinite(arr).all():
            raise ValueError("Embeddings must be finite vectors, one per input")
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        if (norms == 0).any():
            raise ValueError("Embeddings must have nonzero norms")
        return (arr / norms).tolist()
