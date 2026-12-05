"""Release traceability: prompt fingerprint and the release manifest of a gated image.

`eki release-manifest` (run by release.yml after a green gate) writes release.json into the
index snapshot, so the image carries the proof of what was evaluated: git commit, experiment
config, provider profile, snapshot checksum, models, prompt fingerprint, gate metrics.
At startup the runtime compares that record with what it is about to serve and refuses any
difference (another config, another snapshot, another model), so a deployment cannot quietly
serve something other than what passed the gate.
"""

from __future__ import annotations

import hashlib
import inspect
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from eki.config import Settings

RELEASE_FILE = "release.json"
SCHEMA_VERSION = 1


def prompt_version() -> str:
    """Short fingerprint of every prompt the pipeline sends (answer, rewrite, rerank).

    The user-prompt layout is code, so its source is part of the fingerprint: any wording or
    layout change yields a new version, recorded in evaluation reports and releases.
    """
    from eki.adapters.llm.retrieval import RERANK_PROMPT, REWRITE_PROMPT
    from eki.domain.services.qa import ABSTAIN_TOKEN, SYSTEM_PROMPTS, build_user_prompt

    parts = [
        *(f"{style}:{text}" for style, text in sorted(SYSTEM_PROMPTS.items())),
        f"abstain:{ABSTAIN_TOKEN}",
        f"rewrite:{REWRITE_PROMPT}",
        f"rerank:{RERANK_PROMPT}",
        f"user:{inspect.getsource(build_user_prompt)}",
    ]
    return hashlib.sha256("\n\0".join(parts).encode()).hexdigest()[:12]


def read_release(index_dir: Path) -> dict[str, Any] | None:
    path = index_dir / RELEASE_FILE
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def check_release(
    release: dict[str, Any], settings: Settings, snapshot_sha256: str | None
) -> list[str]:
    """Differences between a release record and the runtime about to serve it."""
    expected = {
        "config": settings.experiment,
        "snapshot_sha256": snapshot_sha256,
        "llm_model": settings.llm_model,
        "embedding_model": settings.embedding_model,
        "prompt_style": settings.prompt_style,
        "prompt_version": prompt_version(),
    }
    return [
        f"{key} is {actual!r}, the release gated {release.get(key)!r}"
        for key, actual in expected.items()
        if release.get(key) != actual
    ]


def build_release_manifest(
    report: dict[str, Any],
    index_manifest: dict[str, Any],
    *,
    git_sha: str,
    gate_config: str,
    baseline: str | None,
) -> dict[str, Any]:
    """Release record from an evaluation report that passed the gate, for this snapshot.

    Raises ValueError when the report does not describe this snapshot and this code: the
    manifest must never certify something that was not evaluated.
    """
    problems = []
    if report.get("index_version") != index_manifest.get("index_version"):
        problems.append(
            f"report evaluated index {report.get('index_version')!r}, "
            f"snapshot is {index_manifest.get('index_version')!r}"
        )
    if report.get("snapshot_sha256") != index_manifest.get("snapshot_sha256"):
        problems.append("report snapshot_sha256 differs from the snapshot manifest")
    if report.get("prompt_version") != prompt_version():
        problems.append("prompts changed since the evaluation")
    if str(report.get("mode", "")).startswith("offline"):
        problems.append("an offline (simulated) evaluation cannot certify a release")
    if problems:
        raise ValueError("; ".join(problems))
    return {
        "schema": SCHEMA_VERSION,
        "created_at": datetime.now(UTC).isoformat(),
        "git_sha": git_sha,
        "config": report.get("experiment"),
        "providers": report.get("providers"),
        "index_version": index_manifest.get("index_version"),
        "snapshot_sha256": index_manifest.get("snapshot_sha256"),
        "embedding_model": report.get("embedding_model"),
        "llm_model": report.get("model_version"),
        "served_model": report.get("served_model"),
        "judge_model": report.get("judge_model"),
        "prompt_style": report.get("prompt_style"),
        "prompt_version": report.get("prompt_version"),
        "evaluation": {
            "checked_at_utc": report.get("checked_at_utc"),
            "mode": report.get("mode"),
            "questions": report.get("questions"),
            "ragas_status": report.get("ragas_status"),
            "metrics": report.get("metrics"),
        },
        "gate": {"config": gate_config, "baseline": baseline, "passed": True},
    }
