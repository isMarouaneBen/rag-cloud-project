"""Embedder factory: "<provider>:<model>" -> EmbedderPort."""

from eki.domain.ports import EmbedderPort


def build_embedder(spec: str, ollama_base_url: str = "http://localhost:11434") -> EmbedderPort:
    provider, _, model = spec.partition(":")
    if provider == "fake":
        from eki.adapters.embeddings.fake import FakeEmbedder

        return FakeEmbedder()
    if provider == "ollama":
        from eki.adapters.embeddings.ollama import OllamaEmbedder

        return OllamaEmbedder(model=model or "bge-m3", base_url=ollama_base_url)
    if provider == "azure":
        from eki.adapters.embeddings.azure import AzureEmbedder

        return AzureEmbedder(deployment=model or "embeddings")
    raise ValueError(f"Unknown embedding provider '{provider}' in '{spec}' (ollama|fake|azure)")
