"""Evaluation: run the RAG on the question set, score with RAGAS, log everything to MLflow.

Outputs a per-question CSV (used by error_analysis) and aggregate metrics (used by gate).
"""

from typing import Any


def evaluate(config: dict[str, Any], output_dir: str = "reports") -> dict[str, float]:
    """Return aggregate metrics: RAGAS means plus latency_p50_s / latency_p95_s."""
    raise NotImplementedError("evaluate: week 2")
