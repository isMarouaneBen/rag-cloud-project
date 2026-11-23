"""Runtime settings. Every value can be overridden with an EKI_* environment variable.

No secret lives here: secrets (JWT key, Azure keys) are read from the environment only.
"""

from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EKI_", env_file=".env", extra="ignore")

    # LLM: "<provider>:<model>", provider in {ollama, azure, openai, test}
    llm_model: str = "ollama:qwen2.5:7b-instruct"
    ollama_base_url: str = "http://localhost:11434"
    llm_timeout_s: float = Field(default=30.0, gt=0, allow_inf_nan=False)
    llm_temperature: float = 0.0
    llm_max_retries: int = Field(default=1, ge=0)

    # Embeddings: "<provider>:<model>", provider in {ollama, fake}
    embedding_model: str = "ollama:bge-m3"

    # Retrieval
    top_k: int = Field(default=3, gt=0)
    min_score: float = Field(default=0.35, ge=-1, le=1, allow_inf_nan=False)
    prompt_style: Literal["simple", "strict"] = "simple"

    # Paths
    corpus_dir: Path = Path("data/corpus")
    index_dir: Path = Path("data/index/current")

    # Ingestion
    chunk_size: int = Field(default=450, gt=0)
    chunk_overlap: int = Field(default=50, ge=0)
    max_file_mb: int = Field(default=10, gt=0)

    @model_validator(mode="after")
    def validate_overlap(self) -> Self:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self


def load_yaml(path: str | Path) -> dict[str, Any]:
    """Read a YAML file (evaluation configs, gate config) as a nested dict."""
    with Path(path).open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a YAML mapping")
    return data


def settings_from_yaml(path: str | Path, **overrides: Any) -> Settings:
    """Precedence: explicit overrides > environment > .env > YAML > defaults."""
    values = load_yaml(path)

    class ConfiguredSettings(Settings):
        @classmethod
        def settings_customise_sources(
            cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
        ):
            return (
                init_settings,
                env_settings,
                dotenv_settings,
                lambda: values,
                file_secret_settings,
            )

    return ConfiguredSettings(**overrides)
