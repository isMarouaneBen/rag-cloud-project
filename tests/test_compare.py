"""Paired significance checks of evaluation/compare.py (pure functions, no reports on disk)."""

import importlib.util
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def compare():
    script = Path(__file__).resolve().parents[1] / "evaluation" / "compare.py"
    spec = importlib.util.spec_from_file_location("compare", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def scored(qid: str, faithfulness: float) -> dict:
    return {
        "id": qid,
        "category": "sourceable",
        "abstained": False,
        "ragas": {"faithfulness": faithfulness},
    }


def test_consistent_gain_is_established(compare):
    a = [scored(f"G{i}", 0.5) for i in range(20)]
    b = [scored(f"G{i}", 0.8 + 0.01 * (i % 3)) for i in range(20)]
    out = compare.paired_ragas_delta(a, b, "faithfulness", resamples=2000)
    assert out["n"] == 20
    assert out["delta"] == pytest.approx(0.3095, abs=1e-3)
    assert 0 < out["ci_low"] <= out["delta"] <= out["ci_high"]


def test_noisy_difference_keeps_zero_in_the_interval(compare):
    a = [scored(f"G{i}", 0.5) for i in range(10)]
    b = [scored(f"G{i}", 1.0 if i % 2 else 0.0) for i in range(10)]
    out = compare.paired_ragas_delta(a, b, "faithfulness", resamples=2000)
    assert out["ci_low"] < 0 < out["ci_high"]


def test_only_questions_scored_in_both_runs_are_paired(compare):
    a = [
        scored("G1", 0.2),
        scored("G2", 0.4),
        {"id": "G3", "category": "sourceable", "abstained": True},
    ]
    b = [scored("G1", 0.6), scored("G3", 0.9)]
    out = compare.paired_ragas_delta(a, b, "faithfulness", resamples=200)
    assert out["n"] == 1
    assert out["delta"] == pytest.approx(0.4)


def test_reports_without_per_question_scores_are_flagged(compare):
    rows = [{"id": "G1", "category": "sourceable", "abstained": False}]
    assert compare.paired_ragas_delta(rows, rows, "faithfulness")["n"] == 0


def test_bootstrap_is_reproducible(compare):
    a = [scored(f"G{i}", 0.1 * (i % 7)) for i in range(15)]
    b = [scored(f"G{i}", 0.1 * ((i + 2) % 7)) for i in range(15)]
    first = compare.paired_ragas_delta(a, b, "faithfulness", resamples=500)
    assert first == compare.paired_ragas_delta(a, b, "faithfulness", resamples=500)


def row(qid: str, abstained: bool, category: str = "sourceable") -> dict:
    return {"id": qid, "category": category, "abstained": abstained}


def test_mcnemar_counts_only_discordant_sourceable_questions(compare):
    a = [
        row("G1", False),
        row("G2", False),
        row("G3", True),
        row("G21", False, "unanswerable"),
    ]
    b = [
        row("G1", True),
        row("G2", False),
        row("G3", True),
        row("G21", True, "unanswerable"),
    ]
    out = compare.mcnemar_answered(a, b)
    assert (out["a_only"], out["b_only"]) == (1, 0)
    assert out["p_value"] == pytest.approx(1.0)


def test_mcnemar_detects_a_one_sided_shift(compare):
    a = [row(f"G{i}", False) for i in range(8)]
    b = [row(f"G{i}", True) for i in range(8)]
    # 8 discordant questions, all one way: p = 2 / 2**8.
    assert compare.mcnemar_answered(a, b)["p_value"] == pytest.approx(2 / 256)


def test_mcnemar_without_discordance_is_uninformative(compare):
    rows = [row("G1", False), row("G2", True)]
    assert compare.mcnemar_answered(rows, rows) == {
        "a_only": 0,
        "b_only": 0,
        "p_value": 1.0,
    }
