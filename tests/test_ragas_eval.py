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
    scores, status, samples, judge_tokens, failures = evaluator.run_ragas(
        sample_rows, None
    )
    assert failures == 0
    assert status == "scored 2 sample(s)"
    assert samples == 2
    assert judge_tokens is None  # the stub result tracks no tokens
    assert scores == pytest.approx(
        {"faithfulness": 0.8, "answer_relevancy": 0.6, "context_precision": 0.75}
    )


def test_per_question_scores_are_kept_in_the_rows(monkeypatch, evaluator, sample_rows):
    sample_rows.insert(1, {**sample_rows[0], "abstained": True})
    mock_judge_result(
        monkeypatch,
        evaluator,
        [
            {"faithfulness": 0.6, "answer_relevancy": 0.8, "context_precision": 1.0},
            {"faithfulness": 1.0, "answer_relevancy": 0.4, "context_precision": 0.5},
        ],
    )
    evaluator.run_ragas(sample_rows, None)
    assert sample_rows[0]["ragas"]["faithfulness"] == 0.6
    assert "ragas" not in sample_rows[1]  # abstained: not judged
    assert sample_rows[2]["ragas"] == {
        "faithfulness": 1.0,
        "answer_relevancy": 0.4,
        "context_precision": 0.5,
    }


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf")])
def test_a_judge_failure_is_excluded_and_counted_not_averaged(
    monkeypatch, evaluator, sample_rows, bad_value
):
    sample_rows[0]["id"], sample_rows[1]["id"] = "G01", "G31"
    mock_judge_result(
        monkeypatch,
        evaluator,
        [
            {"faithfulness": 0.8, "answer_relevancy": 0.6, "context_precision": 1.0},
            {
                "faithfulness": 0.0,
                "answer_relevancy": 0.0,
                "context_precision": bad_value,
            },
        ],
    )
    run = evaluator.run_ragas(sample_rows, None)
    # The failed answer leaves all three means, not only the metric that failed.
    assert run.scores == pytest.approx(
        {"faithfulness": 0.8, "answer_relevancy": 0.6, "context_precision": 1.0}
    )
    assert (run.samples, run.failures) == (1, 1)
    assert run.status == "scored 1 sample(s); judge failed on 1: G31"
    assert sample_rows[1]["ragas_failed"] == ["context_precision"]
    assert "ragas" not in sample_rows[1]


def test_a_judge_that_scores_nothing_leaves_ragas_missing(
    monkeypatch, evaluator, sample_rows
):
    nan = float("nan")
    mock_judge_result(
        monkeypatch,
        evaluator,
        [{"faithfulness": nan, "answer_relevancy": 1.0, "context_precision": 1.0}] * 2,
    )
    run = evaluator.run_ragas(sample_rows, None)
    assert run.scores is None
    assert "no finite score" in run.status


def test_incomplete_judge_results_stay_missing(monkeypatch, evaluator, sample_rows):
    mock_judge_result(
        monkeypatch,
        evaluator,
        [{"faithfulness": 1.0, "answer_relevancy": 1.0, "context_precision": 1.0}],
    )
    scores, status, *_ = evaluator.run_ragas(sample_rows, None)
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


def test_judge_tokens_are_summed_across_models(evaluator):
    from types import SimpleNamespace

    from ragas.cost import TokenUsage

    single = SimpleNamespace(
        total_tokens=lambda: TokenUsage(input_tokens=7, output_tokens=3)
    )
    assert evaluator.judge_token_usage(single) == (7, 3)
    several = SimpleNamespace(
        total_tokens=lambda: [
            TokenUsage(input_tokens=7, output_tokens=3, model="a"),
            TokenUsage(input_tokens=1, output_tokens=1, model="b"),
        ]
    )
    assert evaluator.judge_token_usage(several) == (8, 4)


def test_azure_judge_uses_judge_model_when_set(monkeypatch, evaluator):
    from eki.config import Settings

    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://test.openai.azure.com/")
    settings = Settings(
        _env_file=None,
        llm_model="azure:chat",
        judge_model="azure:judge",
        embedding_model="azure:embeddings",
    )
    llm, _ = evaluator.build_ragas_judge(settings)
    assert llm.langchain_llm.deployment_name == "judge"
    assert (
        evaluator.judge_spec(Settings(_env_file=None, llm_model="azure:chat"))
        == "azure:chat"
    )


def test_judge_and_embeddings_must_share_a_provider(evaluator):
    from eki.config import Settings

    settings = Settings(
        _env_file=None,
        llm_model="azure:chat",
        judge_model="openai:gpt",
        embedding_model="azure:e",
    )
    with pytest.raises(ValueError, match="same provider"):
        evaluator.build_ragas_judge(settings)


def test_all_questions_share_one_event_loop(evaluator, monkeypatch):
    """One loop per question broke pooled model connections: every other answer abstained."""
    import asyncio

    loops = []

    async def fake_question(runtime, item, scopes):
        loops.append(asyncio.get_running_loop())
        return {"id": item["id"]}

    monkeypatch.setattr(evaluator, "evaluate_question", fake_question)
    golden = [{"id": f"G{i}"} for i in range(4)]
    rows = asyncio.run(evaluator.evaluate_all(None, golden, {}))
    assert [r["id"] for r in rows] == ["G0", "G1", "G2", "G3"]
    assert len(set(map(id, loops))) == 1


def test_ragas_judges_the_answer_without_citation_tags(evaluator):
    """Citation tags are not claims: left in, they halved faithfulness of correct answers."""
    text = "Le crédit est de 22 jours ouvrés [RH-001 | section Règle]. Voir aussi [IT-2|3]."
    assert (
        evaluator.strip_citation_tags(text)
        == "Le crédit est de 22 jours ouvrés. Voir aussi."
    )
    assert (
        evaluator.strip_citation_tags("Sans citation [note].")
        == "Sans citation [note]."
    )


def test_ragas_samples_are_stripped(evaluator, monkeypatch, sample_rows):
    import ragas

    seen = {}
    sample_rows[0]["answer"] = "Casablanca [PUB-1 | Adresse]."
    monkeypatch.setattr(evaluator, "build_ragas_judge", lambda settings: (None, None))

    def fake_evaluate(dataset, **kwargs):
        seen["answers"] = list(dataset["answer"])
        raise RuntimeError("stop after capture")

    monkeypatch.setattr(ragas, "evaluate", fake_evaluate)
    result = evaluator.run_ragas(sample_rows, None)
    assert result.scores is None  # the judge "failed", the report degrades
    assert seen["answers"] == ["Casablanca.", "Casablanca."]
