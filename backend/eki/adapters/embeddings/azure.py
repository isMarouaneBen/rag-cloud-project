"""Azure text-embedding-3-small, 1536 dimensions, Entra ID only (ADR-002)."""

from collections.abc import Sequence

import numpy as np
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from openai import AzureOpenAI
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AzureOpenAISettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    endpoint: str = Field(default="", validation_alias="AZURE_OPENAI_ENDPOINT")
    api_version: str = Field(default="2024-10-21", validation_alias="OPENAI_API_VERSION")


def _client_options() -> dict:
    settings = AzureOpenAISettings()
    endpoint = settings.endpoint.strip().rstrip("/")
    if not endpoint or "<" in endpoint or not endpoint.startswith("https://"):
        raise ValueError(
            "Set AZURE_OPENAI_ENDPOINT to Terraform output openai_endpoint "
            "(https://<resource>.openai.azure.com/), then authenticate with Entra ID."
        )
    credential = DefaultAzureCredential()
    return {
        "azure_endpoint": endpoint,
        "api_version": settings.api_version,
        "azure_ad_token_provider": get_bearer_token_provider(
            credential, "https://cognitiveservices.azure.com/.default"
        ),
        "timeout": 60.0,
        "max_retries": 2,
    }


def build_azure_client() -> AzureOpenAI:
    return AzureOpenAI(**_client_options())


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
