"""Release traceability: prompt fingerprint, release manifest, runtime refusal of a mismatch."""

import json
from pathlib import Path

import pytest
from eki.adapters.index.faiss_index import read_manifest
from eki.config import Settings
from eki.release import (
    RELEASE_FILE,
    build_release_manifest,
    check_release,
    prompt_version,
)
from eki.runtime import RuntimeLoadError, build_runtime

GOOD_METRICS = {
    "faithfulness": 0.9,
    "answer_relevancy": 0.85,
    "citation_accuracy": 0.95,
    "answer_rate": 0.9,
    "ragas_samples": 18,
    "ragas_judge_failures": 0,
    "acl_leaks": 0,
    "unit_test_failures": 0,
    "latency_p95_ms": 2000,
}


@pytest.fixture
def snapshot(built_index, tmp_path):
    index, _ = built_index
    out = tmp_path / "index"
    index.save(out, extra_manifest={"embedding_model": "fake:hashed-bow"})
    return out


def _settings(index_dir, **kw):
    return Settings(
        _env_file=None,
        index_dir=index_dir,
        embedding_model="fake:x",
        llm_model="test:[ABSTENTION]",
        experiment="A",
        **kw,
    )


def _report(snapshot, **kw):
    manifest = read_manifest(snapshot)
    return {
        "mode": "live:fake:x+test:[ABSTENTION]",
        "experiment": "A",
        "providers": "evaluation/providers/azure.yaml",
        "index_version": manifest["index_version"],
        "snapshot_sha256": manifest["snapshot_sha256"],
        "embedding_model": "fake:x",
        "model_version": "test:[ABSTENTION]",
        "served_model": "gpt-4.1-mini-2025-04-14",
        "judge_model": "test:[ABSTENTION]",
        "prompt_style": "simple",
        "prompt_version": prompt_version(),
        "questions": 30,
        "metrics": GOOD_METRICS,
        **kw,
    }


def _release(snapshot, **report_kw):
    return build_release_manifest(
        _report(snapshot, **report_kw),
        read_manifest(snapshot),
        git_sha="abc123",
        gate_config="evaluation/gate.yaml",
        baseline=None,
    )


def test_prompt_version_is_stable_and_tracks_prompt_changes(monkeypatch):
    from eki.domain.services import qa

    first = prompt_version()
    assert len(first) == 12 and first == prompt_version()
    monkeypatch.setitem(
        qa.SYSTEM_PROMPTS, "simple", qa.SYSTEM_PROMPTS["simple"] + " Sois bref."
    )
    assert prompt_version() != first


def test_release_manifest_records_what_was_gated(snapshot):
    release = _release(snapshot)
    assert release["config"] == "A" and release["git_sha"] == "abc123"
    assert release["snapshot_sha256"] == read_manifest(snapshot)["snapshot_sha256"]
    assert release["served_model"] == "gpt-4.1-mini-2025-04-14"
    assert release["evaluation"]["metrics"]["answer_rate"] == 0.9
    assert release["gate"]["passed"] is True


@pytest.mark.parametrize(
    ("override", "reason"),
    [
        ({"index_version": "v-other"}, "evaluated index"),
        ({"snapshot_sha256": "0" * 64}, "snapshot_sha256"),
        ({"prompt_version": "000000000000"}, "prompts changed"),
        ({"mode": "offline-simulated"}, "offline"),
    ],
)
def test_release_manifest_refuses_a_report_about_something_else(
    snapshot, override, reason
):
    with pytest.raises(ValueError, match=reason):
        _release(snapshot, **override)


def test_runtime_serves_the_gated_release(snapshot):
    release = _release(snapshot)
    (snapshot / RELEASE_FILE).write_text(json.dumps(release), encoding="utf-8")
    runtime = build_runtime(_settings(snapshot))
    assert runtime.release["git_sha"] == "abc123"


@pytest.mark.parametrize(
    ("settings_kw", "field"),
    [
        ({"experiment": "B"}, "config"),
        ({"experiment": None}, "config"),
        ({"prompt_style": "strict"}, "prompt_style"),
        ({"llm_model": "test:other"}, "llm_model"),
    ],
)
def test_runtime_refuses_anything_but_the_gated_release(snapshot, settings_kw, field):
    (snapshot / RELEASE_FILE).write_text(
        json.dumps(_release(snapshot)), encoding="utf-8"
    )
    settings = _settings(snapshot).model_copy(update=settings_kw)
    with pytest.raises(RuntimeLoadError, match=f"Not the gated release: {field}"):
        build_runtime(settings)


def test_check_release_flags_another_snapshot(snapshot):
    problems = check_release(_release(snapshot), _settings(snapshot), "f" * 64)
    assert problems and problems[0].startswith("snapshot_sha256")


def test_release_endpoint_requires_a_token_and_describes_the_runtime(api_client, login):
    client = api_client()
    assert client.get("/api/release").status_code == 401
    token = login(client, "it")
    body = client.get(
        "/api/release", headers={"Authorization": f"Bearer {token}"}
    ).json()
    assert body["index_version"] == "vtest" and body["llm_model"] == "test:fn"
    assert body["prompt_version"] == prompt_version()
    assert body["release"] is None and body["retrieval_mode"] == "dense"


def test_cli_release_manifest_rechecks_the_gate(snapshot, tmp_path):
    from eki.cli import app
    from typer.testing import CliRunner

    report = tmp_path / "report.json"
    args = ["release-manifest", "--report", str(report), "--index", str(snapshot)]
    gate = Path(__file__).resolve().parents[1] / "evaluation" / "gate.yaml"
    args += ["--git-sha", "abc123", "--gate-config", str(gate)]

    failing = _report(snapshot, metrics={**GOOD_METRICS, "answer_rate": 0.1})
    report.write_text(json.dumps(failing), encoding="utf-8")
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 1 and "answer_rate" in result.output
    assert not (snapshot / RELEASE_FILE).exists()

    report.write_text(json.dumps(_report(snapshot)), encoding="utf-8")
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    written = json.loads((snapshot / RELEASE_FILE).read_text(encoding="utf-8"))
    assert written["git_sha"] == "abc123" and written["config"] == "A"
