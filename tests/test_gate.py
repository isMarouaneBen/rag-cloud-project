from rageval.error_analysis import classify
from rageval.gate import check_gate

GATE = {
    "thresholds": {"faithfulness": 0.70, "answer_relevancy": 0.70, "context_recall": 0.60},
    "latency": {"p95_seconds_max": 60},
    "regression": {"max_drop": 0.05},
}

GOOD = {"faithfulness": 0.9, "answer_relevancy": 0.85, "context_recall": 0.8, "latency_p95_s": 20}


def test_gate_passes_on_good_metrics():
    assert check_gate(GOOD, GATE) == []


def test_gate_fails_below_threshold():
    bad = {**GOOD, "faithfulness": 0.5}
    violations = check_gate(bad, GATE)
    assert len(violations) == 1
    assert violations[0].startswith("faithfulness")


def test_gate_reports_missing_metric_and_latency():
    bad = {"faithfulness": 0.9, "answer_relevancy": 0.9, "latency_p95_s": 120}
    violations = check_gate(bad, GATE)
    assert any("context_recall: missing" in v for v in violations)
    assert any("latency_p95_s" in v for v in violations)


def test_gate_detects_regression_vs_baseline():
    baseline = {**GOOD, "faithfulness": 0.98}
    violations = check_gate(GOOD, GATE, baseline)
    assert len(violations) == 1
    assert "dropped" in violations[0]


def test_classify_categories():
    t = GATE["thresholds"]

    def row(recall, faith, rel):
        return {"context_recall": recall, "faithfulness": faith, "answer_relevancy": rel}

    assert classify(row(0.2, 0.9, 0.9), t) == "retrieval_miss"
    assert classify(row(0.9, 0.3, 0.9), t) == "hallucination"
    assert classify(row(0.9, 0.9, 0.3), t) == "irrelevant"
    assert classify(row(0.9, 0.9, 0.9), t) == "ok"
