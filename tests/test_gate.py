from eki.domain.gate import check_gate

GATE = {
    "thresholds": {"faithfulness": 0.70, "answer_relevancy": 0.70, "citation_accuracy": 0.90},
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
    bad = {"faithfulness": 0.9, "answer_relevancy": 0.9, "acl_leaks": 0, "latency_p95_ms": 60000}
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
