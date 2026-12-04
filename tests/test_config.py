import pytest
from eki.config import Settings, load_yaml, settings_from_yaml
from pydantic import ValidationError


def test_settings_precedence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "config.yaml"
    config.write_text("llm_model: test:yaml\ntop_k: 5\n", encoding="utf-8")
    (tmp_path / ".env").write_text("EKI_LLM_MODEL=test:dotenv\n", encoding="utf-8")
    assert settings_from_yaml(config).llm_model == "test:dotenv"
    monkeypatch.setenv("EKI_LLM_MODEL", "test:env")
    settings = settings_from_yaml(config)
    assert settings.llm_model == "test:env" and settings.top_k == 5
    assert settings_from_yaml(config, llm_model="test:cli").llm_model == "test:cli"


@pytest.mark.parametrize(
    "values",
    [
        {"top_k": 0},
        {"min_score": float("nan")},
        {"min_score": 1.1},
        {"prompt_style": "typo"},
        {"chunk_size": 50, "chunk_overlap": 50},
        {"llm_timeout_s": 0},
        {"top_k": 31},
        {"retrieval": {"mode": "unknown"}},
        {"retrieval": {"max_rewrites": 4}},
        {"retrieval": {"rewrite_timeout_s": float("nan")}},
        {"retrieval": {"rrf_k": 0}},
        {"retrieval": {"rerank_candidates": 100}},
        {"retrieval": {"max_context_chars": 0}},
        {"retrieval": {"rerank_typo": True}},
    ],
)
def test_invalid_settings_fail_before_runtime(values):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_yaml_requires_mapping(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("- not a mapping\n", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML mapping"):
        load_yaml(config)


def test_nested_retrieval_environment_overrides_yaml(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "config.yaml"
    config.write_text(
        "retrieval:\n  mode: hybrid\n  max_rewrites: 1\n", encoding="utf-8"
    )
    monkeypatch.setenv("EKI_RETRIEVAL__REWRITE", "false")
    settings = settings_from_yaml(config)
    assert settings.retrieval.mode == "hybrid"
    assert settings.retrieval.max_rewrites == 1 and settings.retrieval.rewrite is False


def test_azure_profile_prices_the_chat_deployment():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    s = settings_from_yaml(
        root / "evaluation/configs/A.yaml",
        providers=root / "evaluation/providers/azure.yaml",
    )
    assert s.pricing["azure:chat"].input > 0
    assert s.pricing["azure:chat"].output > 0


@pytest.mark.parametrize(
    "price",
    [{"input": -1, "output": 1}, {"input": 1}, {"input": 1, "output": 1, "x": 0}],
)
def test_invalid_price_is_rejected(price):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, pricing={"azure:chat": price})
