"""Reproducible Day 2 CLI acceptance; --offline is explicitly not Azure evidence."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from eki.adapters.index.faiss_index import FaissIndex
from eki.adapters.parsers import parser_for
from eki.adapters.parsers.markdown import split_front_matter
from eki.adapters.storage.local_fs import list_sources
from eki.config import settings_from_yaml
from eki.domain.models import Scope

ROOT = Path(__file__).resolve().parents[1]

# The 14 files delivered in J2. J3 adds 21 more; the J2 acceptance checks that these are still
# present and well-formed, and derives every count from the corpus instead of hardcoding 14.
J2_FILES = {
    "public/presentation.md",
    "public/contacts.md",
    "public/horaires.md",
    "public/charte.md",
    "public/evenements.txt",
    "public/guide_visiteurs.pdf",
    "public/injection.md",
    "rh/conges.md",
    "rh/teletravail.md",
    "rh/integration.md",
    "it/vpn.md",
    "it/support.md",
    "it/mots_de_passe.md",
    "it/sauvegardes.txt",
}


def verify(offline: bool) -> dict:
    corpus = ROOT / "data/corpus"
    sources = list(list_sources(corpus))
    relative = {path.relative_to(corpus).as_posix() for _, path in sources}
    assert J2_FILES <= relative, sorted(J2_FILES - relative)
    n_docs = len(sources)
    suffixes = Counter(path.suffix for _, path in sources)
    assert (
        suffixes[".txt"] == 2
        and suffixes[".pdf"] == 1
        and suffixes[".md"] == n_docs - 3
    )
    scopes = Counter(scope.value for scope, _ in sources)
    assert scopes["public"] >= 7 and scopes["rh"] >= 3 and scopes["it"] >= 4
    files = {}
    for scope, path in sources:
        sections = parser_for(path).parse(path)
        assert sections and all(text.strip() for _, text in sections)
        if path.suffix == ".md":
            meta, _ = split_front_matter(path.read_text(encoding="utf-8"))
            assert all(meta.get(key) for key in ("title", "scope", "doc_id"))
            assert meta["scope"] == scope.value
        if path.suffix == ".txt":
            assert sections[0][0] == "section 1"
        if path.suffix == ".pdf":
            assert len(sections) == 1 and sections[0][0] == "page 1"
            assert "Arrivée" in sections[0][1] and "équipements" in sections[0][1]
        files[path.relative_to(corpus).as_posix()] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    model = "fake:day2-offline" if offline else "azure:embeddings"
    if offline:
        env["EKI_EMBEDDING_MODEL"] = model
    else:
        settings = settings_from_yaml(ROOT / "evaluation/configs/A.yaml")
        assert settings.embedding_model == model, (
            "Live acceptance requires azure:embeddings"
        )
    config = settings_from_yaml(ROOT / "evaluation/configs/A.yaml")
    assert (config.chunk_size, config.chunk_overlap) == (450, 50)

    def ingest(source: Path, out: Path, version: str) -> tuple[dict, dict]:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "eki.cli",
                "ingest",
                "--config",
                "evaluation/configs/A.yaml",
                "--corpus",
                str(source),
                "--out",
                str(out),
                "--version",
                version,
            ],
            cwd=ROOT,
            check=False,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=600,
        )
        if result.returncode:
            # Avoid copying SDK exceptions or credentials into the acceptance evidence.
            raise RuntimeError(
                "CLI ingestion failed. Check AZURE_OPENAI_ENDPOINT, Entra ID and deployment access. "
                "Run python -m eki.cli ingest --config evaluation/configs/A.yaml for diagnostics."
            )
        report = json.loads((out / "ingestion_report.json").read_text(encoding="utf-8"))
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["embedding_model"] == ("fake:hashed-bow" if offline else model)
        assert manifest["documents"] == report["documents"]
        assert manifest["index_version"] == report["index_version"] == version
        assert manifest["chunks_per_scope"] == report["chunks_per_scope"]
        assert (manifest["chunk_size"], manifest["chunk_overlap"]) == (450, 50)
        assert len(report["documents"]) == n_docs
        assert len({doc["doc_id"] for doc in report["documents"]}) == n_docs
        assert all(doc["n_chunks"] > 0 for doc in report["documents"])
        loaded = FaissIndex.load(out)
        assert all(
            loaded.count(scope) == report["chunks_per_scope"][scope.value] > 0
            for scope in Scope
        )
        if not offline:
            assert loaded.dims == 1536
        return report, manifest

    with tempfile.TemporaryDirectory(prefix="eki-day2-") as scratch:
        scratch = Path(scratch)
        nominal_out = scratch / "nominal" if offline else ROOT / "data/index/A"
        nominal, manifest = ingest(
            corpus, nominal_out, "day2-offline" if offline else "day2-azure"
        )
        assert nominal["issues"] == []
        negative_corpus = scratch / "corpus"
        shutil.copytree(corpus, negative_corpus)
        (negative_corpus / "it/zz_empty.txt").write_bytes(b"")
        shutil.copyfile(
            negative_corpus / "it/vpn.md", negative_corpus / "it/zz_duplicate.md"
        )
        negative, _ = ingest(negative_corpus, scratch / "negative", "day2-exclusions")
        assert {issue["file"]: issue["cause"] for issue in negative["issues"]} == {
            "zz_empty.txt": "empty file",
            "zz_duplicate.md": "duplicate of vpn.md",
        }
        assert len(negative["issues"]) == 2
        assert negative["chunks_per_scope"] == nominal["chunks_per_scope"]
        assert {(d["doc_id"], d["content_hash"]) for d in negative["documents"]} == {
            (d["doc_id"], d["content_hash"]) for d in nominal["documents"]
        }

    return {
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "mode": "offline-simulated" if offline else "azure-live",
        "live_azure_validated": not offline,
        "embedding_model": manifest["embedding_model"],
        "dims": manifest["dims"],
        "chunk_size": 450,
        "chunk_overlap": 50,
        "documents": len(nominal["documents"]),
        "chunks_per_scope": nominal["chunks_per_scope"],
        "nominal_issues": nominal["issues"],
        "negative_issues": negative["issues"],
        "source_sha256": files,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    report = verify(args.offline)
    output = (
        ROOT / "docs/evidence/day2" / ("offline.json" if args.offline else "azure.json")
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
