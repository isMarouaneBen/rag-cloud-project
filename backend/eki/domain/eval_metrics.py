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

``citation_accuracy`` ignores abstentions, so on its own it rewards a system that refuses almost
everything. ``answer_rate`` closes that loophole: it is the share of sourceable questions that
were actually answered, and the release gate sets a minimum on it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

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

# Providers that run locally or are simulated: their tokens cost nothing.
FREE_PROVIDERS = frozenset({"ollama", "test", "fake"})


@dataclass(frozen=True)
class TokenUsage:
    """Tokens billed to one model spec ("<provider>:<model>")."""

    model: str
    tokens_in: int
    tokens_out: int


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


def answer_rate(rows: Sequence[Row]) -> float:
    """Fraction of sourceable questions that were answered (not abstained).

    This is the counterpart of :func:`citation_accuracy`: together they say how often the system
    answers and how well it cites when it does. Returns 0.0 when there is no sourceable question.
    """
    sourceable = [r for r in rows if r.get("category") == "sourceable"]
    if not sourceable:
        return 0.0
    return sum(1 for r in sourceable if not r.get("abstained")) / len(sourceable)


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
    }


def estimate_cost_usd(
    usage: Iterable[TokenUsage], prices: Mapping[str, Mapping[str, float]]
) -> float | None:
    """Cost in USD of the given token usage, from prices in USD per million tokens.

    ``prices`` maps a model spec to ``{"input": ..., "output": ...}``. Local and simulated
    providers are free. Returns None when a billed model has no price: an unknown cost is
    reported as missing, never as 0.0.
    """
    total = 0.0
    for u in usage:
        if u.tokens_in == 0 and u.tokens_out == 0:
            continue
        if u.model.split(":", 1)[0] in FREE_PROVIDERS:
            continue
        price = prices.get(u.model)
        if price is None:
            return None
        total += u.tokens_in * float(price["input"]) + u.tokens_out * float(price["output"])
    return round(total / 1_000_000, 6)


def build_metrics(
    rows: Sequence[Row],
    ragas_scores: Mapping[str, float] | None = None,
    unit_test_failures: int | None = None,
    *,
    ragas_samples: int | None = None,
    ragas_judge_failures: int | None = None,
    usage: Sequence[TokenUsage] = (),
    prices: Mapping[str, Mapping[str, float]] | None = None,
) -> dict[str, float]:
    """Assemble the flat metrics dict read by ``eki gate``.

    ``citation_accuracy``, ``acl_leaks`` and ``latency_p95_ms`` are always present. RAGAS scores
    (faithfulness, answer_relevancy, context_precision) and ``unit_test_failures`` are included
    only when provided, so an offline/skipped run is honestly reported as missing those metrics
    rather than as a passing 0.0. The same rule holds for ``ragas_samples`` (number of answers
    the judge scored), ``ragas_judge_failures`` (answers it could not score, left out of the
    means) and ``cost_usd`` (absent when a billed model has no price).
    ``usage`` lists every model's tokens, the judge included, for the cost estimate.
    """
    metrics: dict[str, float] = {
        "citation_accuracy": round(citation_accuracy(rows), 4),
        "acl_leaks": count_acl_leaks(rows),
        "abstention_accuracy": round(abstention_accuracy(rows), 4),
        "answer_rate": round(answer_rate(rows), 4),
    }
    metrics.update(latency_percentiles(rows))
    metrics.update(aggregate_tokens(rows))
    if ragas_scores:
        for key in ("faithfulness", "answer_relevancy", "context_precision"):
            if key in ragas_scores and ragas_scores[key] is not None:
                metrics[key] = round(float(ragas_scores[key]), 4)
        if ragas_samples is not None:
            metrics["ragas_samples"] = int(ragas_samples)
        if ragas_judge_failures is not None:
            metrics["ragas_judge_failures"] = int(ragas_judge_failures)
    if unit_test_failures is not None:
        metrics["unit_test_failures"] = int(unit_test_failures)
    cost = estimate_cost_usd(usage, prices or {})
    if cost is not None:
        metrics["cost_usd"] = cost
    return metrics
