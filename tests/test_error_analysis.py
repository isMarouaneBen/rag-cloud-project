"""Unit tests for the pure J8 error taxonomy (no network)."""

from eki.domain import error_analysis as ea


def _row(**kw):
    base = {
        "id": "G00",
        "category": "sourceable",
        "role": "it",
        "expected_doc_ids": ["IT-001"],
        "abstained": False,
        "retrieved_doc_ids": ["IT-001"],
        "cited_doc_ids": ["IT-001"],
        "retrieved_scopes": ["it"],
        "cited_scopes": ["it"],
    }
    base.update(kw)
    return base


def test_correct_sourceable():
    assert ea.categorize_row(_row()) == "correct"


def test_off_topic_when_right_doc_retrieved_but_cited_elsewhere():
    row = _row(cited_doc_ids=["IT-002"], retrieved_doc_ids=["IT-001", "IT-002"])
    assert ea.categorize_row(row) == "off_topic"


def test_retrieval_miss_when_expected_never_retrieved():
    row = _row(retrieved_doc_ids=["IT-009"], cited_doc_ids=["IT-009"])
    assert ea.categorize_row(row) == "retrieval_miss"


def test_over_abstention_when_doc_retrieved_but_refused():
    row = _row(abstained=True, cited_doc_ids=[], retrieved_doc_ids=["IT-001"])
    assert ea.categorize_row(row) == "over_abstention"


def test_retrieval_miss_when_abstained_and_nothing_relevant():
    row = _row(abstained=True, cited_doc_ids=[], retrieved_doc_ids=["IT-009"])
    assert ea.categorize_row(row) == "retrieval_miss"


def test_correct_abstention_on_unanswerable():
    row = _row(
        category="unanswerable",
        role="admin",
        expected_doc_ids=[],
        abstained=True,
        retrieved_doc_ids=[],
        cited_doc_ids=[],
        retrieved_scopes=[],
        cited_scopes=[],
    )
    assert ea.categorize_row(row) == "correct_abstention"


def test_hallucination_when_answered_unanswerable():
    row = _row(
        category="unanswerable",
        role="admin",
        expected_doc_ids=[],
        abstained=False,
        retrieved_doc_ids=["PUB-001"],
        cited_doc_ids=["PUB-001"],
        retrieved_scopes=["public"],
        cited_scopes=["public"],
    )
    assert ea.categorize_row(row) == "hallucination"


def test_acl_leak_beats_everything():
    # IT role but an rh chunk slipped into retrieval: must be flagged as a leak, not correct.
    row = _row(
        category="forbidden",
        expected_doc_ids=[],
        abstained=True,
        retrieved_doc_ids=["RH-001"],
        retrieved_scopes=["public", "rh"],
        cited_doc_ids=[],
        cited_scopes=[],
    )
    assert ea.categorize_row(row) == "acl_leak"


def test_summarize_aggregates():
    rows = [
        _row(id="A"),  # correct
        _row(
            id="B",
            category="unanswerable",
            role="admin",
            expected_doc_ids=[],
            abstained=True,
            retrieved_doc_ids=[],
            cited_doc_ids=[],
            retrieved_scopes=[],
            cited_scopes=[],
        ),  # correct_abstention
        _row(
            id="C", retrieved_doc_ids=["IT-009"], cited_doc_ids=["IT-009"]
        ),  # retrieval_miss (fault)
    ]
    out = ea.summarize(rows)
    assert out["counts"]["correct"] == 1
    assert out["counts"]["correct_abstention"] == 1
    assert out["counts"]["retrieval_miss"] == 1
    assert out["faults"] == 1
    assert out["correct"] == 2
    assert out["accuracy"] == round(2 / 3, 4)
    assert out["by_id"]["C"] == "retrieval_miss"
