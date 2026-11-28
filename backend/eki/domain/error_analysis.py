"""Pure error taxonomy for the J8 A/B analysis (no network, no I/O).

Each evaluated golden-set row is sorted into exactly one category, mapping the cahier's
"retrieval miss / hallucination / hors sujet" onto signals we already record per row:

    acl_leak           a retrieved/cited chunk is outside the role's scopes (most severe)
    correct            sourceable, answered, every expected document cited
    off_topic          sourceable, answered, the expected doc was retrieved but the answer
                       grounded itself elsewhere (hors sujet)
    retrieval_miss     sourceable, the expected document was never retrieved
    over_abstention    sourceable, the expected doc WAS retrieved yet the assistant abstained
    hallucination      unanswerable/forbidden but the assistant answered anyway
    correct_abstention unanswerable/forbidden and the assistant abstained

Only ``acl_leak``, ``off_topic``, ``retrieval_miss`` and ``hallucination`` are faults; the rest
are correct behaviour. :func:`summarize` aggregates the counts for a whole run.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

from eki.domain.acl import allowed_scopes
from eki.domain.models import Role

Row = Mapping[str, object]

CATEGORIES = (
    "correct",
    "correct_abstention",
    "off_topic",
    "retrieval_miss",
    "over_abstention",
    "hallucination",
    "acl_leak",
)
FAULTS = ("acl_leak", "off_topic", "retrieval_miss", "hallucination")


def _as_set(value: object) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        return {value}
    if isinstance(value, Iterable):
        return {str(v) for v in value}
    return {str(value)}


def _leaks(row: Row) -> bool:
    try:
        allowed = {s.value for s in allowed_scopes(Role(str(row.get("role"))))}
    except ValueError:
        allowed = set()
    seen = _as_set(row.get("retrieved_scopes")) | _as_set(row.get("cited_scopes"))
    return bool(seen - allowed)


def categorize_row(row: Row) -> str:
    """Return the single error/behaviour category for one evaluated row."""
    if _leaks(row):
        return "acl_leak"
    category = row.get("category")
    abstained = bool(row.get("abstained"))
    expected = _as_set(row.get("expected_doc_ids"))
    retrieved = _as_set(row.get("retrieved_doc_ids"))
    cited = _as_set(row.get("cited_doc_ids"))

    if category == "sourceable":
        if abstained:
            return "over_abstention" if expected & retrieved else "retrieval_miss"
        if expected and expected <= cited:
            return "correct"
        if expected & retrieved:
            return "off_topic"
        return "retrieval_miss"
    # unanswerable / forbidden: the only correct behaviour is to abstain
    return "correct_abstention" if abstained else "hallucination"


def summarize(rows: Sequence[Row]) -> dict:
    """Aggregate categories for a run: per-category counts, fault total, accuracy."""
    labelled = [(row, categorize_row(row)) for row in rows]
    counts = Counter(label for _, label in labelled)
    total = len(rows) or 1
    faults = sum(counts[f] for f in FAULTS)
    correct = counts["correct"] + counts["correct_abstention"]
    return {
        "counts": {c: counts.get(c, 0) for c in CATEGORIES},
        "faults": faults,
        "fault_rate": round(faults / total, 4),
        "correct": correct,
        "accuracy": round(correct / total, 4),
        "by_id": {str(row.get("id")): label for row, label in labelled},
    }
