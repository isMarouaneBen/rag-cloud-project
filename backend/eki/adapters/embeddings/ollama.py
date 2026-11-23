"""Embeddings through the Ollama HTTP API (POST /api/embed). Vectors are L2-normalised."""

from collections.abc import Sequence

import httpx
import numpy as np


class OllamaEmbedder:
    def __init__(
        self,
        model: str = "bge-m3",
        base_url: str = "http://localhost:11434",
        timeout_s: float = 120.0,
        batch_size: int = 16,
    ) -> None:
        self.model_name = f"ollama:{model}"
        self._model = model
        self._client = httpx.Client(base_url=base_url, timeout=timeout_s)
        self._batch = batch_size
        self.dims = len(self._call(["dimension probe"])[0])

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self._batch):
            out.extend(self._call(list(texts[i : i + self._batch])))
        return out

    def _call(self, texts: list[str]) -> list[list[float]]:
        r = self._client.post("/api/embed", json={"model": self._model, "input": texts})
        r.raise_for_status()
        arr = np.asarray(r.json()["embeddings"], dtype=np.float32)
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return (arr / norms).tolist()
