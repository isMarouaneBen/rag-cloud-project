import pytest
from eki.domain.gate import check_gate

GATE = {
    "thresholds": {
        "faithfulness": 0.70,
        "answer_relevancy": 0.70,
        "citation_accuracy": 0.90,
    },
    "maximums": {"acl_leaks": 0},
    "latency": {"p95_ms_max": 30000},
    "regression": {"faithfulness": 0.05},
}

GOOD = {
    "faithfulness": 0.9,
    "answer_relevancy": 0.85,
    "citation_accuracy": 0.95,
    "acl_leaks": 0,
    "latency_p95_ms": 8000,
}


def test_gate_passes_on_good_metrics():
    assert check_gate(GOOD, GATE) == []


def test_gate_fails_below_threshold():
    violations = check_gate({**GOOD, "faithfulness": 0.5}, GATE)
    assert len(violations) == 1 and violations[0].startswith("faithfulness")


def test_gate_fails_on_any_acl_leak():
    violations = check_gate({**GOOD, "acl_leaks": 1}, GATE)
    assert violations == ["acl_leaks: 1.000 > maximum 0"]


def test_gate_reports_missing_metric_and_latency():
    bad = {
        "faithfulness": 0.9,
        "answer_relevancy": 0.9,
        "acl_leaks": 0,
        "latency_p95_ms": 60000,
    }
    violations = check_gate(bad, GATE)
    assert any("citation_accuracy: missing" in v for v in violations)
    assert any("latency_p95_ms" in v for v in violations)


def test_gate_detects_regression_vs_baseline():
    baseline = {**GOOD, "faithfulness": 0.98}
    violations = check_gate(GOOD, GATE, baseline)
    assert len(violations) == 1 and "dropped" in violations[0]


def test_gate_tolerates_small_regression():
    baseline = {**GOOD, "faithfulness": 0.93}
    assert check_gate(GOOD, GATE, baseline) == []


@pytest.mark.parametrize("name", ["faithfulness", "acl_leaks", "latency_p95_ms"])
@pytest.mark.parametrize(
    "value", [float("nan"), float("inf"), float("-inf"), "0", True, None]
)
def test_gate_rejects_invalid_metrics(name, value):
    assert check_gate({**GOOD, name: value}, GATE)


def test_gate_requires_configured_latency():
    metrics = {k: v for k, v in GOOD.items() if k != "latency_p95_ms"}
    assert check_gate(metrics, GATE) == ["latency_p95_ms: missing metric"]


@pytest.mark.parametrize("baseline", [{}, {"faithfulness": float("nan")}])
def test_gate_rejects_incomplete_or_invalid_baseline(baseline):
    assert any("baseline faithfulness" in v for v in check_gate(GOOD, GATE, baseline))


def test_gate_rejects_empty_configuration():
    assert check_gate(GOOD, {})


def test_gate_rejects_nonfinite_threshold():
    assert check_gate(GOOD, {"thresholds": {"faithfulness": float("nan")}})


def test_release_gate_blocks_over_abstention_and_thin_samples():
    from pathlib import Path

    from eki.config import load_yaml

    gate = load_yaml(Path(__file__).resolve().parents[1] / "evaluation" / "gate.yaml")
    passing = {
        **GOOD,
        "answer_rate": 0.9,
        "ragas_samples": 18,
        "ragas_judge_failures": 1,
        "unit_test_failures": 0,
    }
    assert check_gate(passing, gate) == []
    # Refusing nearly every answerable question keeps citation_accuracy perfect: still blocked.
    refusing = {**passing, "answer_rate": 0.05, "ragas_samples": 1}
    violations = check_gate(refusing, gate)
    assert any(v.startswith("answer_rate") for v in violations)
    assert any(v.startswith("ragas_samples") for v in violations)


def test_release_gate_caps_judge_failures_and_requires_the_count():
    from pathlib import Path

    from eki.config import load_yaml

    gate = load_yaml(Path(__file__).resolve().parents[1] / "evaluation" / "gate.yaml")
    passing = {**GOOD, "answer_rate": 0.9, "ragas_samples": 18, "unit_test_failures": 0}
    broad_failure = check_gate({**passing, "ragas_judge_failures": 6}, gate)
    assert any(v.startswith("ragas_judge_failures") for v in broad_failure)
    # A report that does not say how many answers the judge dropped cannot pass.
    assert any(v.startswith("ragas_judge_failures") for v in check_gate(passing, gate))
