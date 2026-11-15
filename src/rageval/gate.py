"""Quality gate: compare aggregate metrics against configs/gate.yaml.

Pure logic, no LLM involved, so it is fully unit-tested.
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

    p95_max = gate_config.get("latency", {}).get("p95_seconds_max")
    p95 = metrics.get("latency_p95_s")
    if p95_max is not None and p95 is not None and p95 > p95_max:
        violations.append(f"latency_p95_s: {p95:.1f}s > {p95_max}s")

    max_drop = gate_config.get("regression", {}).get("max_drop")
    if baseline and max_drop is not None:
        for name in gate_config.get("thresholds", {}):
            if name in metrics and name in baseline:
                drop = baseline[name] - metrics[name]
                if drop > max_drop:
                    violations.append(
                        f"{name}: dropped {drop:.3f} vs baseline ({baseline[name]:.3f} -> "
                        f"{metrics[name]:.3f}), max allowed {max_drop:.2f}"
                    )
    return violations
