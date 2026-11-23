"""Quality gate (§6.4): compare candidate metrics against thresholds and a baseline.

Pure logic, no LLM involved, fully unit-tested. Metric keys are produced by the evaluation
module; the gate configuration lives in evaluation/gate.yaml.
"""

from typing import Any


def check_gate(
    metrics: dict[str, float],
    gate_config: dict[str, Any],
    baseline: dict[str, float] | None = None,
) -> list[str]:
    """Return the list of violated rules (empty list means the gate passes)."""
    violations: list[str] = []

    for name, minimum in gate_config.get("thresholds", {}).items():
        value = metrics.get(name)
        if value is None:
            violations.append(f"{name}: missing metric")
        elif value < minimum:
            violations.append(f"{name}: {value:.3f} < threshold {minimum:.2f}")

    for name, maximum in gate_config.get("maximums", {}).items():
        value = metrics.get(name)
        if value is None:
            violations.append(f"{name}: missing metric")
        elif value > maximum:
            violations.append(f"{name}: {value:.3f} > maximum {maximum}")

    p95_max = gate_config.get("latency", {}).get("p95_ms_max")
    p95 = metrics.get("latency_p95_ms")
    if p95_max is not None and p95 is not None and p95 > p95_max:
        violations.append(f"latency_p95_ms: {p95:.0f}ms > {p95_max}ms")

    regression: dict[str, float] = gate_config.get("regression", {})
    if baseline:
        for name, max_drop in regression.items():
            if name in metrics and name in baseline:
                drop = baseline[name] - metrics[name]
                if drop > max_drop:
                    violations.append(
                        f"{name}: dropped {drop:.3f} vs baseline ({baseline[name]:.3f} -> "
                        f"{metrics[name]:.3f}), max allowed {max_drop:.2f}"
                    )
    return violations
