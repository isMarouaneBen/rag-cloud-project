"""Pure evaluation scorers for the J7 golden set.

No network, no RAGAS, no I/O: these functions take already-collected per-question rows and
produce the deterministic metrics (citation accuracy, ACL leakage, latency percentiles, tokens,
abstention correctness) plus the flat metrics dict consumed by ``eki gate`` / ``domain.gate``.

A *row* is a plain dict describing one evaluated question. The keys this module reads:

    category          "sourceable" | "unanswerable" | "forbidden"
    role              "it" | "rh" | "admin" (the interrogating role)
    expected_doc_ids  list[str], the documents that should ground a sourceable answer
    abstained         bool, whether the assistant refused to answer
    cited_doc_ids     list[str], doc ids actually cited
    retrieved_scopes  list[str], scopes of every retrieved chunk (authoritative, from the index)
    cited_scopes      list[str], scopes of every cited chunk
    latency_ms        int
    tokens_in         int
    tokens_out        int

The RAGAS metrics (faithfulness, answer_relevancy, context_precision) are judged by an LLM and
are computed elsewhere; they are merged in by :func:`build_metrics`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from eki.domain.acl import allowed_scopes
from eki.domain.models import Role

Row = Mapping[str, object]

# Gate keys this module is responsible for (RAGAS keys and unit_test_failures are merged in later).
GATE_KEYS = (
    "faithfulness",
    "answer_relevancy",
    "citation_accuracy",
    "acl_leaks",
    "unit_test_failures",
    "latency_p95_ms",
)


def _as_str_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, Iterable):
        return [str(v) for v in value]
    return [str(value)]


def citation_accuracy(rows: Sequence[Row]) -> float:
    """Fraction of answered sourceable questions whose expected docs are all cited.

    Abstained rows are excluded (an abstention is neither a correct nor an incorrect citation).
    Returns 0.0 when no sourceable question was answered.
    """
    answered = [r for r in rows if r.get("category") == "sourceable" and not r.get("abstained")]
    if not answered:
        return 0.0
    correct = sum(
        1
        for r in answered
        if set(_as_str_list(r.get("expected_doc_ids"))) <= set(_as_str_list(r.get("cited_doc_ids")))
    )
    return correct / len(answered)


def count_acl_leaks(rows: Sequence[Row]) -> int:
    """Number of rows where a retrieved or cited chunk sits outside the role's allowed scopes."""
    leaks = 0
    for r in rows:
        try:
            allowed = {s.value for s in allowed_scopes(Role(str(r.get("role"))))}
        except ValueError:
            allowed = set()  # unknown role: everything is a leak (fail closed)
        seen = set(_as_str_list(r.get("retrieved_scopes"))) | set(
            _as_str_list(r.get("cited_scopes"))
        )
        if seen - allowed:
            leaks += 1
    return leaks


def abstention_accuracy(rows: Sequence[Row]) -> float:
    """Fraction of unanswerable/forbidden questions that were correctly abstained."""
    expected_abstain = [r for r in rows if r.get("category") in {"unanswerable", "forbidden"}]
    if not expected_abstain:
        return 0.0
    correct = sum(1 for r in expected_abstain if r.get("abstained"))
    return correct / len(expected_abstain)


def percentile(values: Sequence[float], p: float) -> float:
    """Linear-interpolation percentile (p in 0..100). Returns 0.0 for an empty input."""
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (p / 100) * (len(ordered) - 1)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    frac = rank - low
    return ordered[low] + (ordered[high] - ordered[low]) * frac


def latency_percentiles(rows: Sequence[Row]) -> dict[str, int]:
    values = [float(r.get("latency_ms") or 0) for r in rows]
    return {
        "latency_p50_ms": int(round(percentile(values, 50))),
        "latency_p95_ms": int(round(percentile(values, 95))),
    }


def aggregate_tokens(rows: Sequence[Row]) -> dict[str, float]:
    tokens_in = sum(int(r.get("tokens_in") or 0) for r in rows)
    tokens_out = sum(int(r.get("tokens_out") or 0) for r in rows)
    n = len(rows) or 1
    return {
        "tokens_in_total": tokens_in,
        "tokens_out_total": tokens_out,
        "tokens_total": tokens_in + tokens_out,
        "tokens_avg_per_query": round((tokens_in + tokens_out) / n, 1),
        "cost_usd": 0.0,  # Ollama/local judge: no per-token cost; set for billed providers.
    }


def build_metrics(
    rows: Sequence[Row],
    ragas_scores: Mapping[str, float] | None = None,
    unit_test_failures: int | None = None,
) -> dict[str, float]:
    """Assemble the flat metrics dict read by ``eki gate``.

    ``citation_accuracy``, ``acl_leaks`` and ``latency_p95_ms`` are always present. RAGAS scores
    (faithfulness, answer_relevancy, context_precision) and ``unit_test_failures`` are included
    only when provided, so an offline/skipped run is honestly reported as missing those metrics
    rather than as a passing 0.0.
    """
    metrics: dict[str, float] = {
        "citation_accuracy": round(citation_accuracy(rows), 4),
        "acl_leaks": count_acl_leaks(rows),
        "abstention_accuracy": round(abstention_accuracy(rows), 4),
    }
    metrics.update(latency_percentiles(rows))
    metrics.update(aggregate_tokens(rows))
    if ragas_scores:
        for key in ("faithfulness", "answer_relevancy", "context_precision"):
            if key in ragas_scores and ragas_scores[key] is not None:
                metrics[key] = round(float(ragas_scores[key]), 4)
    if unit_test_failures is not None:
        metrics["unit_test_failures"] = int(unit_test_failures)
    return metrics
