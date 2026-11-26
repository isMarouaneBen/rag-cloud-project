"""Embedder factory: "<provider>:<model>" -> EmbedderPort.

azure:<deployment>      Azure OpenAI embeddings, Entra ID (ADR-002)
openai:<model>          OpenAI embeddings, or any OpenAI-compatible server via openai_base_url
ollama:<model>          local Ollama (/api/embed)
fake:<anything>         deterministic offline embedder for tests
"""

from eki.domain.ports import EmbedderPort


def build_embedder(
    spec: str,
    ollama_base_url: str = "http://localhost:11434",
    openai_base_url: str | None = None,
) -> EmbedderPort:
    provider, _, model = spec.partition(":")
    if provider == "azure":
        from eki.adapters.embeddings.azure import AzureEmbedder

        return AzureEmbedder(deployment=model or "embeddings")
    if provider == "openai":
        from eki.adapters.embeddings.openai import OpenAIEmbedder

        return OpenAIEmbedder(model=model or "text-embedding-3-small", base_url=openai_base_url)
    if provider == "fake":
        from eki.adapters.embeddings.fake import FakeEmbedder

        return FakeEmbedder()
    if provider == "ollama":
        from eki.adapters.embeddings.ollama import OllamaEmbedder

        return OllamaEmbedder(model=model or "bge-m3", base_url=ollama_base_url)
    raise ValueError(
        f"Unknown embedding provider '{provider}' in '{spec}' (azure|openai|ollama|fake)"
    )
