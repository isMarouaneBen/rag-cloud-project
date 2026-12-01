"""J3: reproducible build + retrieval acceptance, offline (fake embedder, temp dirs only)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "ingestion" / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def built_index(tmp_path_factory):
    import os

    os.environ["EKI_EMBEDDING_MODEL"] = "fake:day3-test"
    try:
        out = tmp_path_factory.mktemp("index") / "A"
        summary = _load("build_index").build(
            ROOT / "evaluation/configs/A.yaml", out, version="day3-test"
        )
    finally:
        os.environ.pop("EKI_EMBEDDING_MODEL", None)
    return out, summary


def test_build_index_is_consistent_and_covers_the_full_corpus(built_index):
    out, summary = built_index
    assert summary["problems"] == [] and summary["issues"] == []
    assert summary["documents"] == 35
    assert set(summary["chunks_per_scope"]) == {"public", "it", "rh"}
    assert all(n > 0 for n in summary["chunks_per_scope"].values())
    assert summary["index_version"] == "day3-test"
    assert (out / "build_summary.json").exists() and (out / "manifest.json").exists()


def test_build_is_reproducible_for_the_same_corpus(built_index, tmp_path, monkeypatch):
    _, first = built_index
    monkeypatch.setenv("EKI_EMBEDDING_MODEL", "fake:day3-test")
    second = _load("build_index").build(
        ROOT / "evaluation/configs/A.yaml", tmp_path / "again", version="day3-test"
    )
    assert second["corpus_sha256"] == first["corpus_sha256"]
    assert second["chunks_per_scope"] == first["chunks_per_scope"]
    assert second["problems"] == []


def test_ten_questions_three_roles_no_acl_leak(built_index):
    from eki.adapters.embeddings import build_embedder

    out, _ = built_index
    report = _load("verify_day3").check(out, build_embedder("fake:day3-test"), k=3)
    assert report["role_runs"] == 30 and report["questions"] == 10
    assert report["acl_leaks"] == []
    # Every row for role `it` is free of rh chunks and vice versa, whatever the fake ranking did.
    for row in report["rows"]:
        scopes = {t["scope"] for t in row["top"]}
        if row["role"] == "it":
            assert "rh" not in scopes
        if row["role"] == "rh":
            assert "it" not in scopes
