"""Azure text-embedding-3-small, 1536 dimensions, Entra ID only (ADR-002)."""

from collections.abc import Sequence

import numpy as np
from openai import AzureOpenAI

from eki.adapters.azure_openai import build_azure_client


class AzureEmbedder:
    dims = 1536

    def __init__(
        self,
        deployment: str = "embeddings",
        *,
        client: AzureOpenAI | None = None,
        batch_size: int = 16,
    ) -> None:
        if not deployment or batch_size <= 0:
            raise ValueError("deployment must be nonempty and batch_size must be positive")
        self.model_name = f"azure:{deployment}"
        self._deployment = deployment
        self._batch = batch_size
        self._client = client if client is not None else build_azure_client()

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch):
            batch = list(texts[start : start + self._batch])
            response = self._client.embeddings.create(
                model=self._deployment, input=batch, dimensions=self.dims, encoding_format="float"
            )
            rows = sorted(response.data, key=lambda row: row.index)
            if [row.index for row in rows] != list(range(len(batch))):
                raise ValueError("Azure embeddings response has missing or duplicate input indexes")
            arr = np.asarray([row.embedding for row in rows], dtype=np.float32)
            if arr.shape != (len(batch), self.dims) or not np.isfinite(arr).all():
                raise ValueError("Azure embeddings must be finite vectors of 1536 dimensions")
            norms = np.linalg.norm(arr, axis=1, keepdims=True)
            if not np.isfinite(norms).all() or (norms == 0).any():
                raise ValueError("Azure embeddings must have finite, nonzero norms")
            vectors.extend((arr / norms).tolist())
        return vectors
