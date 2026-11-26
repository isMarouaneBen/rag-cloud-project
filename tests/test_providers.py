"""Provider profiles: the same experiment YAML runs on a local model or on the cloud.

No network: OpenAI clients are replaced by mocks, PydanticAI models are only constructed.
"""

from pathlib import Path
from unittest.mock import Mock

import pytest
from eki.adapters.embeddings import build_embedder
from eki.adapters.embeddings import openai as openai_embeddings
from eki.adapters.llm.pydantic_ai import build_model
from eki.config import settings_from_yaml

REPO = Path(__file__).resolve().parents[1]
CONFIGS = sorted((REPO / "evaluation" / "configs").glob("*.yaml"))
PROFILES = sorted((REPO / "evaluation" / "providers").glob("*.yaml"))


@pytest.fixture
def layout(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("EKI_PROVIDERS", raising=False)
    monkeypatch.delenv("EKI_LLM_MODEL", raising=False)
    (tmp_path / "providers").mkdir()
    (tmp_path / "configs").mkdir()
    (tmp_path / "providers" / "local.yaml").write_text(
        "llm_model: test:local\nembedding_model: fake:local\nllm_timeout_s: 120\n",
        encoding="utf-8",
    )
    (tmp_path / "providers" / "cloud.yaml").write_text(
        "llm_model: test:cloud\nembedding_model: fake:cloud\nllm_timeout_s: 30\n",
        encoding="utf-8",
    )
    config = tmp_path / "configs" / "A.yaml"
    config.write_text(
        "providers: ../providers/cloud.yaml\ntop_k: 7\nllm_timeout_s: 45\n",
        encoding="utf-8",
    )
    return tmp_path, config


def test_providers_key_is_relative_to_the_config_file(layout):
    tmp_path, config = layout
    s = settings_from_yaml(config)
    assert s.llm_model == "test:cloud" and s.embedding_model == "fake:cloud"
    assert s.top_k == 7
    assert s.providers == tmp_path / "configs" / ".." / "providers" / "cloud.yaml"


def test_experiment_yaml_overrides_the_provider_profile(layout):
    _, config = layout
    assert settings_from_yaml(config).llm_timeout_s == 45


def test_explicit_profile_swaps_cloud_for_local_without_touching_the_experiment(layout):
    _, config = layout
    s = settings_from_yaml(config, providers="providers/local.yaml")
    assert s.llm_model == "test:local" and s.embedding_model == "fake:local"
    assert s.top_k == 7  # experiment values kept


def test_env_profile_beats_yaml_key_and_explicit_argument_beats_env(
    layout, monkeypatch
):
    _, config = layout
    monkeypatch.setenv("EKI_PROVIDERS", "providers/local.yaml")
    assert settings_from_yaml(config).llm_model == "test:local"
    assert (
        settings_from_yaml(config, providers="providers/cloud.yaml").llm_model
        == "test:cloud"
    )


def test_environment_still_overrides_every_yaml_layer(layout, monkeypatch):
    _, config = layout
    monkeypatch.setenv("EKI_LLM_MODEL", "test:env")
    assert settings_from_yaml(config).llm_model == "test:env"


def test_nested_blocks_merge_key_by_key(layout):
    tmp_path, config = layout
    (tmp_path / "providers" / "local.yaml").write_text(
        "llm_model: test:local\nretrieval:\n  generation_timeout_s: 180\n  rerank: false\n",
        encoding="utf-8",
    )
    config.write_text(
        "providers: ../providers/local.yaml\nretrieval:\n  mode: dense\n  rerank: true\n",
        encoding="utf-8",
    )
    r = settings_from_yaml(config).retrieval
    assert r.generation_timeout_s == 180  # from the profile, kept
    assert r.mode == "dense" and r.rerank is True  # experiment wins on shared keys


def test_local_profiles_raise_stage_timeouts_under_experiment_a(monkeypatch):
    monkeypatch.delenv("EKI_PROVIDERS", raising=False)
    a = REPO / "evaluation" / "configs" / "A.yaml"
    for name in ("local.yaml", "openai-compatible.yaml"):
        profile = REPO / "evaluation" / "providers" / name
        s = settings_from_yaml(a, providers=profile, _env_file=None)
        assert s.retrieval.generation_timeout_s >= 120 and s.retrieval.mode == "dense"
    assert settings_from_yaml(a, _env_file=None).retrieval.generation_timeout_s == 30


def test_config_without_providers_key_keeps_working(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("EKI_PROVIDERS", raising=False)
    config = tmp_path / "c.yaml"
    config.write_text("llm_model: test:inline\n", encoding="utf-8")
    s = settings_from_yaml(config)
    assert s.llm_model == "test:inline" and s.providers is None


def test_missing_profile_fails_loudly(layout):
    _, config = layout
    with pytest.raises(FileNotFoundError):
        settings_from_yaml(config, providers="providers/nope.yaml")


@pytest.mark.parametrize("config", CONFIGS, ids=lambda p: p.name)
@pytest.mark.parametrize("profile", PROFILES, ids=lambda p: p.name)
def test_every_shipped_experiment_loads_with_every_shipped_profile(
    config, profile, monkeypatch
):
    monkeypatch.delenv("EKI_PROVIDERS", raising=False)
    s = settings_from_yaml(config, providers=profile, _env_file=None)
    provider = s.llm_model.partition(":")[0]
    assert provider in {"ollama", "azure", "openai"}
    assert s.embedding_model.partition(":")[0] in {"ollama", "azure", "openai"}
    assert s.providers == profile


def test_shipped_experiments_default_to_azure(monkeypatch):
    monkeypatch.delenv("EKI_PROVIDERS", raising=False)
    for name in ("A.yaml", "B.yaml", "production.yaml"):
        s = settings_from_yaml(REPO / "evaluation" / "configs" / name, _env_file=None)
        assert s.llm_model == "azure:chat" and s.embedding_model == "azure:embeddings"
    local = settings_from_yaml(
        REPO / "evaluation" / "configs" / "local.yaml", _env_file=None
    )
    assert local.llm_model.startswith("ollama:") and local.embedding_model.startswith(
        "ollama:"
    )


def test_openai_model_targets_a_local_openai_compatible_server(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    model = build_model(
        "openai:qwen2.5-7b-instruct", openai_base_url="http://localhost:8000/v1"
    )
    assert model.model_name == "qwen2.5-7b-instruct"
    assert str(model.client.base_url).rstrip("/") == "http://localhost:8000/v1"


def test_llm_spec_requires_a_model_name():
    with pytest.raises(ValueError, match="<provider>:<model>"):
        build_model("ollama:")


def _fake_openai_client(dims: int = 8) -> Mock:
    client = Mock()

    def create(model, input, encoding_format):
        rows = [
            Mock(index=i, embedding=[float(i + 1)] * dims) for i in range(len(input))
        ]
        return Mock(data=list(reversed(rows)))

    client.embeddings.create.side_effect = create
    return client


def test_openai_embedder_probes_dims_and_normalises(monkeypatch):
    monkeypatch.setattr(
        openai_embeddings, "OpenAI", lambda **kwargs: _fake_openai_client(8)
    )
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    embedder = build_embedder(
        "openai:bge-m3", openai_base_url="http://localhost:8000/v1"
    )
    assert embedder.model_name == "openai:bge-m3" and embedder.dims == 8
    vectors = embedder.embed(["a", "b", "c"])
    assert len(vectors) == 3 and all(len(v) == 8 for v in vectors)
    for v in vectors:
        assert abs(sum(x * x for x in v) - 1.0) < 1e-5


def test_openai_embedder_without_key_or_base_url_fails_before_network(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        build_embedder("openai:text-embedding-3-small")


def test_embedder_factory_rejects_unknown_provider():
    with pytest.raises(ValueError, match="azure\\|openai\\|ollama\\|fake"):
        build_embedder("huggingface:bge-m3")
