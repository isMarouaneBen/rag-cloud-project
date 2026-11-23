"""Runtime settings. Every value can be overridden with an EKI_* environment variable.

No secret lives here: secrets (JWT key, Azure keys) are read from the environment only.
"""

from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EKI_", env_file=".env", extra="ignore")

    # LLM: "<provider>:<model>", provider in {ollama, azure, openai, test}
    llm_model: str = "ollama:qwen2.5:7b-instruct"
    ollama_base_url: str = "http://localhost:11434"
    llm_timeout_s: float = 30.0
    llm_temperature: float = 0.0
    llm_max_retries: int = 1

    # Embeddings: "<provider>:<model>", provider in {ollama, fake}
    embedding_model: str = "ollama:bge-m3"

    # Retrieval
    top_k: int = 3
    min_score: float = 0.35  # cosine similarity below which a chunk is not used as evidence
    prompt_style: str = "simple"  # simple (config A) | strict (config B)

    # Paths
    corpus_dir: Path = Path("data/corpus")
    index_dir: Path = Path("data/index/current")

    # Ingestion
    chunk_size: int = 450
    chunk_overlap: int = 50
    max_file_mb: int = 10


def load_yaml(path: str | Path) -> dict[str, Any]:
    """Read a YAML file (evaluation configs, gate config) as a nested dict."""
    with Path(path).open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def settings_from_yaml(path: str | Path, **overrides: Any) -> Settings:
    """Build Settings from a YAML config (evaluation/configs/A.yaml) plus explicit overrides."""
    return Settings(**{**load_yaml(path), **overrides})
