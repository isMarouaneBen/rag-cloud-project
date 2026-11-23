"""Quality gate (§6.4): compare candidate metrics against thresholds and a baseline.

Pure logic, no LLM involved, fully unit-tested. Metric keys are produced by the evaluation
module; the gate configuration lives in evaluation/gate.yaml.
"""

import math
from typing import Any


def _valid_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check_gate(
    metrics: dict[str, float],
    gate_config: dict[str, Any],
    baseline: dict[str, float] | None = None,
) -> list[str]:
    """Return the list of violated rules (empty list means the gate passes)."""
    violations: list[str] = []
    if not any(gate_config.get(key) for key in ("thresholds", "maximums", "latency", "regression")):
        return ["gate configuration: no rules defined"]

    def metric(name: str, values: dict, prefix: str = "") -> float | None:
        value = values.get(name)
        if value is None:
            violations.append(f"{prefix}{name}: missing metric")
        elif not _valid_number(value):
            violations.append(f"{prefix}{name}: expected a finite number")
        else:
            return value
        return None

    for name, minimum in gate_config.get("thresholds", {}).items():
        value = metric(name, metrics)
        if not _valid_number(minimum):
            violations.append(f"{name}: invalid threshold")
        elif value is not None and value < minimum:
            violations.append(f"{name}: {value:.3f} < threshold {minimum:.2f}")

    for name, maximum in gate_config.get("maximums", {}).items():
        value = metric(name, metrics)
        if not _valid_number(maximum):
            violations.append(f"{name}: invalid maximum")
        elif value is not None and value > maximum:
            violations.append(f"{name}: {value:.3f} > maximum {maximum}")

    p95_max = gate_config.get("latency", {}).get("p95_ms_max")
    if "p95_ms_max" in gate_config.get("latency", {}):
        p95 = metric("latency_p95_ms", metrics)
        if not _valid_number(p95_max):
            violations.append("latency_p95_ms: invalid maximum")
        elif p95 is not None and p95 > p95_max:
            violations.append(f"latency_p95_ms: {p95:.0f}ms > {p95_max}ms")

    regression: dict[str, float] = gate_config.get("regression", {})
    if baseline is not None:
        for name, max_drop in regression.items():
            candidate = metric(name, metrics)
            reference = metric(name, baseline, "baseline ")
            if not _valid_number(max_drop) or max_drop < 0:
                violations.append(f"{name}: invalid regression limit")
            elif candidate is not None and reference is not None:
                drop = reference - candidate
                if drop > max_drop:
                    violations.append(
                        f"{name}: dropped {drop:.3f} vs baseline ({baseline[name]:.3f} -> "
                        f"{metrics[name]:.3f}), max allowed {max_drop:.2f}"
                    )
    return violations
