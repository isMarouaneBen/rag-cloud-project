"""Runtime settings. Every value can be overridden with an EKI_* environment variable.

No secret lives here: secrets (JWT key, Azure keys) are read from the environment only.
"""

import os
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from eki.domain.models import RetrievalOptions


class ModelPrice(BaseModel):
    """List price of one model, in USD per million tokens (evaluation cost estimate only)."""

    model_config = ConfigDict(extra="forbid")

    input: float = Field(ge=0, allow_inf_nan=False)
    output: float = Field(ge=0, allow_inf_nan=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EKI_", env_file=".env", extra="ignore", env_nested_delimiter="__"
    )

    # Provider profile (evaluation/providers/*.yaml). The experiment YAML names it with
    # `providers:`; the CLI `--providers` flag or EKI_PROVIDERS overrides it. The domain only
    # sees "<provider>:<model>" specs, so switching local <-> cloud is a YAML change.
    providers: Path | None = None
    # Name of the experiment YAML (its stem: "A", "production"...), set by settings_from_yaml.
    # A gated release records it, and the runtime refuses to serve another one.
    experiment: str | None = None

    # LLM: "<provider>:<model>", provider in {ollama, azure, openai, test}
    llm_model: str = "ollama:qwen2.5:7b-instruct"
    rewrite_model: str | None = None  # None inherits llm_model.
    rerank_model: str | None = None
    # RAGAS judge for evaluation runs. None reuses llm_model, so the model grades its own answers
    # (self-preference bias): the report then flags judge_is_generator.
    judge_model: str | None = None
    ollama_base_url: str = "http://localhost:11434"
    # OpenAI-compatible endpoint for "openai:" specs: OpenAI itself when None, otherwise vLLM,
    # LM Studio, LiteLLM... Credentials stay in OPENAI_API_KEY.
    openai_base_url: str | None = None
    llm_timeout_s: float = Field(default=30.0, gt=0, allow_inf_nan=False)
    llm_temperature: float = 0.0
    llm_max_retries: int = Field(default=1, ge=0)

    # Evaluation cost estimate: {"<provider>:<model>": {input, output}} in USD per million tokens.
    # Local and simulated providers are free; a billed model without a price leaves cost_usd unset.
    pricing: dict[str, ModelPrice] = Field(default_factory=dict)

    # Explicit providers: local Ollama, direct OpenAI, Azure OpenAI, or offline test fake.
    embedding_model: str = "ollama:bge-m3"

    # Retrieval
    top_k: int = Field(default=3, gt=0, le=30)
    min_score: float = Field(default=0.35, ge=-1, le=1, allow_inf_nan=False)
    prompt_style: Literal["simple", "strict"] = "simple"
    retrieval: RetrievalOptions = Field(default_factory=RetrievalOptions)

    # Paths
    corpus_dir: Path = Path("data/corpus")
    index_dir: Path = Path("data/index/local")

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


def _resolve_providers(
    config_path: Path, values: dict[str, Any], providers: str | Path | None
) -> Path | None:
    """Provider profile: explicit argument > EKI_PROVIDERS > `providers:` key of the YAML.

    The YAML key is resolved relative to the config file; the two others relative to the cwd.
    """
    declared = values.pop("providers", None)
    if providers is not None:
        return Path(providers)
    if os.environ.get("EKI_PROVIDERS"):
        return Path(os.environ["EKI_PROVIDERS"])
    if declared is None:
        return None
    declared = Path(declared)
    return declared if declared.is_absolute() else (config_path.parent / declared)


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursive dict merge: nested mappings (e.g. `retrieval:`) merge key by key."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def settings_from_yaml(
    path: str | Path, providers: str | Path | None = None, **overrides: Any
) -> Settings:
    """Precedence: overrides > environment > .env > experiment YAML > provider YAML > defaults.

    The experiment YAML (chunking, top_k, retrieval pipeline) and the provider YAML (which LLM,
    which embedder, endpoints, timeouts) are kept apart so one experiment runs unchanged against
    a local model or a cloud deployment.
    """
    path = Path(path)
    values = {"experiment": path.stem, **load_yaml(path)}
    profile = _resolve_providers(path, values, providers)
    if profile is not None:
        provider_values = load_yaml(profile)
        provider_values.pop("providers", None)
        values = {**deep_merge(provider_values, values), "providers": profile}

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
