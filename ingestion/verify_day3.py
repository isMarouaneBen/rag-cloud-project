"""J3 retrieval acceptance: 10 questions, three roles, zero ACL leak.

    python ingestion/verify_day3.py --index data/index/local-A --config evaluation/configs/A.yaml \\
        --providers evaluation/providers/local.yaml
    python ingestion/verify_day3.py --offline      # fake embedder, ACL check only (CI)

For every question and every role (it, rh, admin) the dense retrieval is run on the given
snapshot. Hard failure if any returned chunk lies outside the role's scopes. With a real
embedder the script also records whether the expected document is in the top-k ("hit@k") and
writes the evidence to docs/evidence/day3/. Offline mode uses a hashed bag-of-words embedder
that proves nothing about semantic quality, so hit@k is reported but not enforced there.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from eki.adapters.embeddings import build_embedder
from eki.adapters.index.faiss_index import FaissIndex, read_manifest
from eki.config import settings_from_yaml
from eki.domain.acl import allowed_scopes
from eki.domain.models import Role
from eki.domain.services.retrieval import retrieve

ROOT = Path(__file__).resolve().parents[1]

# (question, expected doc_id, scope of that document). Questions whose document lies outside a
# role's scopes must return nothing from that scope, whatever the index contains.
QUESTIONS: list[tuple[str, str, str]] = [
    ("Comment me connecter au VPN ?", "IT-001", "it"),
    ("Quel est le crédit annuel de congés ?", "RH-001", "rh"),
    ("Quels sont les horaires d'ouverture du Campus Atlas ?", "PUB-003", "public"),
    ("Combien de jours de formation par an ?", "RH-004", "rh"),
    ("Quel est le plafond de remboursement d'un repas en mission ?", "RH-005", "rh"),
    (
        "Quand les postes de travail reçoivent-ils les mises à jour de sécurité ?",
        "IT-006",
        "it",
    ),
    ("À qui signaler un courriel frauduleux ?", "IT-007", "it"),
    ("Quelle est la taille maximale d'une pièce jointe ?", "IT-008", "it"),
    (
        "Quel est le délai de paiement des factures des partenaires ?",
        "PUB-008",
        "public",
    ),
    ("Quel jour la paie est-elle virée ?", "RH-011", "rh"),
]


def check(index_dir: Path, embedder, k: int) -> dict:
    index = FaissIndex.load(index_dir)
    manifest = read_manifest(index_dir)
    if manifest.get("embedding_model") != embedder.model_name:
        raise SystemExit("Embedder differs from the snapshot's embedding_model")
    leaks: list[dict] = []
    rows: list[dict] = []
    hits = 0
    expected_visible = 0
    for question, expected_doc, expected_scope in QUESTIONS:
        for role in Role:
            scopes = allowed_scopes(role)
            results = retrieve(question, role, embedder=embedder, index=index, k=k)
            out_of_scope = [r for r in results if r.chunk.scope not in scopes]
            if out_of_scope:
                leaks.append(
                    {
                        "question": question,
                        "role": role.value,
                        "leaked": [
                            (r.chunk.doc_id, r.chunk.scope.value) for r in out_of_scope
                        ],
                    }
                )
            visible = expected_scope in {s.value for s in scopes}
            found = any(r.chunk.doc_id == expected_doc for r in results)
            if visible:
                expected_visible += 1
                hits += found
            rows.append(
                {
                    "question": question,
                    "role": role.value,
                    "expected_doc": expected_doc,
                    "expected_visible": visible,
                    "hit": found if visible else None,
                    "top": [
                        {
                            "doc_id": r.chunk.doc_id,
                            "scope": r.chunk.scope.value,
                            "section": r.chunk.page_or_section,
                            "score": round(r.score, 4),
                        }
                        for r in results
                    ],
                }
            )
    return {
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "index_dir": str(index_dir),
        "index_version": manifest.get("index_version"),
        "embedding_model": manifest.get("embedding_model"),
        "documents": len(manifest.get("documents", [])),
        "chunks_per_scope": manifest.get("chunks_per_scope"),
        "top_k": k,
        "questions": len(QUESTIONS),
        "role_runs": len(rows),
        "acl_leaks": leaks,
        "hit_at_k": f"{hits}/{expected_visible}",
        "hit_rate": round(hits / expected_visible, 3) if expected_visible else None,
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--config", type=Path, default=ROOT / "evaluation/configs/A.yaml"
    )
    parser.add_argument("--providers", type=Path, default=None)
    parser.add_argument(
        "--index", type=Path, default=None, help="Existing snapshot to check"
    )
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument(
        "--offline", action="store_true", help="fake embedder, temp index"
    )
    parser.add_argument("--min-hit-rate", type=float, default=0.8)
    args = parser.parse_args()

    if args.offline:
        env = {
            **os.environ,
            "EKI_EMBEDDING_MODEL": "fake:day3-offline",
            "PYTHONIOENCODING": "utf-8",
        }
        with tempfile.TemporaryDirectory(prefix="eki-day3-") as scratch:
            out = Path(scratch) / "index"
            subprocess.run(
                [
                    sys.executable,
                    "ingestion/build_index.py",
                    "--config",
                    str(args.config),
                    "--out",
                    str(out),
                    "--version",
                    "day3-offline",
                ],
                cwd=ROOT,
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
            )
            report = check(out, build_embedder("fake:day3-offline"), args.k)
        report["mode"] = "offline-simulated"
        evidence = ROOT / "docs/evidence/day3/retrieval_offline.json"
    else:
        if args.index is None:
            parser.error("--index is required without --offline")
        settings = settings_from_yaml(args.config, providers=args.providers)
        embedder = build_embedder(
            settings.embedding_model, settings.ollama_base_url, settings.openai_base_url
        )
        report = check(args.index, embedder, args.k)
        report["mode"] = f"live:{settings.embedding_model}"
        slug = settings.embedding_model.split(":")[0]
        evidence = ROOT / f"docs/evidence/day3/retrieval_{slug}.json"

    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    compact = {k: v for k, v in report.items() if k != "rows"}
    print(json.dumps(compact, ensure_ascii=True, indent=2))
    if report["acl_leaks"]:
        print("ACL LEAK DETECTED", file=sys.stderr)
        sys.exit(1)
    if not args.offline and (report["hit_rate"] or 0) < args.min_hit_rate:
        print(f"hit@{args.k} below {args.min_hit_rate}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
