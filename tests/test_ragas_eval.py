"""Exercise the installed RAGAS API and Azure judge wiring without model calls."""

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("ragas") is None, reason="requires backend[eval]"
)


@pytest.fixture
def evaluator():
    script = Path(__file__).resolve().parents[1] / "evaluation" / "run_eval.py"
    spec = importlib.util.spec_from_file_location("run_eval", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def sample_rows():
    return [
        {
            "category": "sourceable",
            "abstained": False,
            "question": "Where is the office?",
            "answer": "Casablanca.",
            "contexts": ["The office is in Casablanca."],
            "ground_truth": "Casablanca.",
        }
        for _ in range(2)
    ]


def mock_judge_result(monkeypatch, evaluator, scores):
    from types import SimpleNamespace

    import ragas

    # A real EvaluationResult needs RAGAS run traces to construct; run_ragas only reads .scores.
    result = SimpleNamespace(scores=scores)
    monkeypatch.setattr(ragas, "evaluate", lambda *args, **kwargs: result)
    monkeypatch.setattr(
        evaluator, "build_ragas_judge", lambda settings: (object(), object())
    )


def test_ragas_result_aggregates_real_per_sample_scores(
    monkeypatch, evaluator, sample_rows
):
    mock_judge_result(
        monkeypatch,
        evaluator,
        [
            {"faithfulness": 0.6, "answer_relevancy": 0.8, "context_precision": 1.0},
            {"faithfulness": 1.0, "answer_relevancy": 0.4, "context_precision": 0.5},
        ],
    )
    scores, status = evaluator.run_ragas(sample_rows, None)
    assert status == "scored 2 sample(s)"
    assert scores == pytest.approx(
        {"faithfulness": 0.8, "answer_relevancy": 0.6, "context_precision": 0.75}
    )


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf")])
def test_partial_judge_failure_cannot_be_averaged_away(
    monkeypatch, evaluator, sample_rows, bad_value
):
    mock_judge_result(
        monkeypatch,
        evaluator,
        [
            {"faithfulness": 1.0, "answer_relevancy": 1.0, "context_precision": 1.0},
            {
                "faithfulness": bad_value,
                "answer_relevancy": 1.0,
                "context_precision": 1.0,
            },
        ],
    )
    scores, status = evaluator.run_ragas(sample_rows, None)
    assert scores is None
    assert "non-finite scores for faithfulness" in status


def test_incomplete_judge_results_stay_missing(monkeypatch, evaluator, sample_rows):
    mock_judge_result(
        monkeypatch,
        evaluator,
        [{"faithfulness": 1.0, "answer_relevancy": 1.0, "context_precision": 1.0}],
    )
    scores, status = evaluator.run_ragas(sample_rows, None)
    assert scores is None
    assert "one score row per sample" in status


def test_azure_judge_imports_and_constructs_without_model_calls(monkeypatch, evaluator):
    from eki.config import Settings
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper

    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://test.openai.azure.com/")
    settings = Settings(
        _env_file=None, llm_model="azure:chat", embedding_model="azure:embeddings"
    )
    llm, embeddings = evaluator.build_ragas_judge(settings)
    assert isinstance(llm, LangchainLLMWrapper)
    assert isinstance(embeddings, LangchainEmbeddingsWrapper)
    assert llm.langchain_llm.deployment_name == "chat"
    assert embeddings.embeddings.deployment == "embeddings"
