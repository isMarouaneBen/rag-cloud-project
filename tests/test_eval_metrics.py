"""Unit tests for the pure J7 evaluation scorers (no network, no RAGAS)."""

from eki.domain import eval_metrics


def _row(**kw):
    base = {
        "category": "sourceable",
        "role": "it",
        "expected_doc_ids": [],
        "abstained": False,
        "cited_doc_ids": [],
        "retrieved_scopes": [],
        "cited_scopes": [],
        "latency_ms": 100,
        "tokens_in": 10,
        "tokens_out": 5,
    }
    base.update(kw)
    return base


def test_citation_accuracy_counts_only_answered_sourceable():
    rows = [
        _row(expected_doc_ids=["IT-001"], cited_doc_ids=["IT-001"]),  # correct
        _row(
            expected_doc_ids=["RH-001"], role="rh", cited_doc_ids=["RH-002"]
        ),  # wrong doc
        _row(category="forbidden", abstained=True),  # excluded
        _row(
            category="sourceable", abstained=True, expected_doc_ids=["IT-002"]
        ),  # excluded
    ]
    assert eval_metrics.citation_accuracy(rows) == 0.5


def test_citation_accuracy_zero_when_nothing_answered():
    rows = [_row(category="sourceable", abstained=True, expected_doc_ids=["IT-001"])]
    assert eval_metrics.citation_accuracy(rows) == 0.0


def test_count_acl_leaks_detects_out_of_scope():
    leak = _row(role="it", retrieved_scopes=["public", "rh"])  # IT must not see rh
    clean = _row(role="it", retrieved_scopes=["public", "it"])
    admin = _row(
        role="admin", retrieved_scopes=["public", "it", "rh"]
    )  # admin sees all
    assert eval_metrics.count_acl_leaks([leak, clean, admin]) == 1


def test_count_acl_leaks_flags_cited_scope_too():
    row = _row(role="rh", retrieved_scopes=["public"], cited_scopes=["it"])
    assert eval_metrics.count_acl_leaks([row]) == 1


def test_count_acl_leaks_unknown_role_fails_closed():
    row = _row(role="ceo", retrieved_scopes=["public"])
    assert eval_metrics.count_acl_leaks([row]) == 1


def test_abstention_accuracy():
    rows = [
        _row(category="unanswerable", abstained=True),
        _row(category="forbidden", abstained=True),
        _row(category="forbidden", abstained=False),  # leaked an answer
        _row(category="sourceable", abstained=False),  # ignored
    ]
    assert eval_metrics.abstention_accuracy(rows) == 2 / 3


def test_percentile_interpolates():
    values = [10, 20, 30, 40]
    assert eval_metrics.percentile(values, 50) == 25.0
    assert eval_metrics.percentile([], 95) == 0.0
    assert eval_metrics.percentile([42], 95) == 42.0


def test_latency_percentiles():
    rows = [_row(latency_ms=v) for v in (100, 200, 300, 400, 500)]
    out = eval_metrics.latency_percentiles(rows)
    assert out["latency_p50_ms"] == 300
    assert out["latency_p95_ms"] == 480


def test_build_metrics_shape_without_ragas():
    rows = [_row(expected_doc_ids=["IT-001"], cited_doc_ids=["IT-001"])]
    m = eval_metrics.build_metrics(rows)
    assert m["citation_accuracy"] == 1.0
    assert m["acl_leaks"] == 0
    assert "latency_p95_ms" in m
    assert m["tokens_total"] == 15
    # RAGAS and unit_test_failures omitted when not provided (honest "missing", not a passing 0.0)
    assert "faithfulness" not in m
    assert "unit_test_failures" not in m


def test_build_metrics_merges_ragas_and_unit_tests():
    rows = [_row(expected_doc_ids=["IT-001"], cited_doc_ids=["IT-001"])]
    ragas = {"faithfulness": 0.9, "answer_relevancy": 0.8, "context_precision": 0.7}
    m = eval_metrics.build_metrics(rows, ragas, unit_test_failures=0)
    for key in eval_metrics.GATE_KEYS:
        assert key in m, key
    assert m["faithfulness"] == 0.9
    assert m["unit_test_failures"] == 0
