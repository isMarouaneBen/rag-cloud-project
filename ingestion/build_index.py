"""Reproducible index build: one command for CI, Docker and the J3/J6 recipes.

    python ingestion/build_index.py --config evaluation/configs/A.yaml --out data/index/A
    python ingestion/build_index.py --config evaluation/configs/A.yaml \\
        --providers evaluation/providers/local.yaml --out data/index/local-A
    EKI_EMBEDDING_MODEL=fake:ci python ingestion/build_index.py --config ... --out /tmp/idx  # CI

Runs `eki ingest`, then re-opens the snapshot and checks that the manifest, the ingestion
report and the FAISS files agree (same version, same documents, vectors == chunks, chunks in
every scope, no unexpected exclusion). Writes `build_summary.json` next to the snapshot and
exits non-zero on any inconsistency, so a broken snapshot never reaches an image.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _corpus_fingerprint(corpus: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(
        p for p in corpus.rglob("*") if p.is_file() and p.name != "README.md"
    ):
        digest.update(path.relative_to(corpus).as_posix().encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def build(
    config: Path,
    out: Path,
    *,
    providers: Path | None = None,
    corpus: Path | None = None,
    version: str | None = None,
    allow_issues: bool = False,
) -> dict:
    from eki.adapters.index.faiss_index import FaissIndex
    from eki.config import settings_from_yaml
    from eki.domain.models import Scope

    settings = settings_from_yaml(config, providers=providers)
    corpus = corpus or settings.corpus_dir
    if not corpus.is_absolute():
        corpus = ROOT / corpus
    cmd = [
        sys.executable,
        "-m",
        "eki.cli",
        "ingest",
        "--config",
        str(config),
        "--out",
        str(out),
    ]
    cmd += ["--corpus", str(corpus)]
    if providers:
        cmd += ["--providers", str(providers)]
    if version:
        cmd += ["--version", version]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYDANTIC_AI_NO_BANNER": "1"}
    result = subprocess.run(
        cmd, check=False, cwd=ROOT, env=env, text=True, encoding="utf-8"
    )
    if result.returncode:
        raise SystemExit(f"eki ingest failed with exit code {result.returncode}")

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    report = json.loads((out / "ingestion_report.json").read_text(encoding="utf-8"))
    problems: list[str] = []
    if manifest["index_version"] != report["index_version"]:
        problems.append("manifest and report disagree on index_version")
    if manifest["documents"] != report["documents"]:
        problems.append("manifest and report disagree on documents")
    if manifest["chunks_per_scope"] != report["chunks_per_scope"]:
        problems.append("manifest and report disagree on chunks_per_scope")
    if (manifest["chunk_size"], manifest["chunk_overlap"]) != (
        settings.chunk_size,
        settings.chunk_overlap,
    ):
        problems.append("manifest chunking differs from the config")
    if not report["documents"]:
        problems.append("no document ingested")
    doc_ids = [d["doc_id"] for d in report["documents"]]
    if len(set(doc_ids)) != len(doc_ids):
        problems.append("duplicate doc_id in the snapshot")
    if any(d["n_chunks"] <= 0 for d in report["documents"]):
        problems.append("a document produced no chunk")
    if report["issues"] and not allow_issues:
        problems.append(f"{len(report['issues'])} file(s) excluded: {report['issues']}")
    index = FaissIndex.load(
        out
    )  # raises when vectors != chunks or the files are inconsistent
    for scope in Scope:
        if index.count(scope) != report["chunks_per_scope"].get(scope.value, 0):
            problems.append(f"FAISS count for {scope.value} differs from the report")
        if index.count(scope) == 0:
            problems.append(f"no chunk in scope {scope.value}")

    summary = {
        "built_at_utc": datetime.now(UTC).isoformat(),
        "config": str(config),
        "providers": str(settings.providers) if settings.providers else None,
        "embedding_model": manifest["embedding_model"],
        "dims": manifest["dims"],
        "index_version": manifest["index_version"],
        "chunk_size": manifest["chunk_size"],
        "chunk_overlap": manifest["chunk_overlap"],
        "documents": len(report["documents"]),
        "chunks_per_scope": report["chunks_per_scope"],
        "issues": report["issues"],
        "corpus_sha256": _corpus_fingerprint(corpus),
        "problems": problems,
    }
    (out / "build_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--providers", type=Path, default=None)
    parser.add_argument("--corpus", type=Path, default=None)
    parser.add_argument(
        "--version", default=None, help="Index version label (default: timestamp)"
    )
    parser.add_argument(
        "--allow-issues",
        action="store_true",
        help="Do not fail when files are excluded",
    )
    args = parser.parse_args()
    summary = build(
        args.config,
        args.out,
        providers=args.providers,
        corpus=args.corpus,
        version=args.version,
        allow_issues=args.allow_issues,
    )
    print(json.dumps(summary, ensure_ascii=True, indent=2))
    if summary["problems"]:
        print("BUILD FAILED:", *summary["problems"], sep="\n  - ", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
