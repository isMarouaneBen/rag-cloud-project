"""Load YAML configuration files (configs/rag.yaml, configs/gate.yaml)."""

from pathlib import Path
from typing import Any

import yaml


def load_config(path: str | Path) -> dict[str, Any]:
    """Read a YAML file and return it as a nested dict."""
    with Path(path).open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def flatten(d: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Flatten a nested dict into dotted keys, for MLflow params (chunking.chunk_size=512)."""
    out: dict[str, Any] = {}
    for key, value in d.items():
        full = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(flatten(value, f"{full}."))
        else:
            out[full] = value
    return out
