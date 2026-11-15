"""Error analysis: rank the worst questions and classify each failure.

Categories:
- retrieval_miss  : context_recall low  -> the right passage was never retrieved
- hallucination   : faithfulness low    -> answer not supported by the retrieved context
- irrelevant      : answer_relevancy low -> answer off-topic although context was fine
- ok              : nothing below the thresholds
"""

from typing import Any


def classify(row: dict[str, float], thresholds: dict[str, float]) -> str:
    """Return the failure category of one evaluated question."""
    if row.get("context_recall", 1.0) < thresholds.get("context_recall", 0.6):
        return "retrieval_miss"
    if row.get("faithfulness", 1.0) < thresholds.get("faithfulness", 0.7):
        return "hallucination"
    if row.get("answer_relevancy", 1.0) < thresholds.get("answer_relevancy", 0.7):
        return "irrelevant"
    return "ok"


def build_report(per_question_csv: str, gate_config: dict[str, Any], output_md: str) -> str:
    """Write a markdown report (worst 10 questions, category counts). Returns the output path."""
    raise NotImplementedError("error_analysis.build_report: week 3")
