from pathlib import Path

import pytest
from eki.adapters.index.faiss_index import FaissIndex, read_manifest
from eki.adapters.parsers import parser_for
from eki.adapters.parsers.markdown import sections_from_markdown, split_front_matter
from eki.adapters.storage.local_fs import list_sources
from eki.domain.models import Scope
from eki.domain.services.ingestion import ingest, sanitize_file_name

from tests.conftest import RH_DOC, front_matter


def test_front_matter_and_sections():
    meta, body = split_front_matter(RH_DOC)
    assert meta == {"title": "Politique de congés", "doc_id": "RH-001", "scope": "rh"}
    sections = sections_from_markdown(body)
    assert [s[0] for s in sections] == [
        "section Congés annuels",
        "section Grille des primes",
    ]
    assert sections[1][1].startswith("Grille des primes")


def test_ingest_builds_documents_chunks_and_manifest(built_index, tmp_path: Path):
    index, report = built_index
    assert report.n_documents == 3
    assert {d.doc_id for d in report.documents} == {"RH-001", "IT-001", "PUB-001"}
    rh = next(d for d in report.documents if d.doc_id == "RH-001")
    assert rh.scope == Scope.RH and rh.n_chunks >= 2 and len(rh.content_hash) == 64
    assert index.count(Scope.RH) == rh.n_chunks
    assert report.issues == []

    out = index.save(tmp_path / "idx", extra_manifest={"chunk_size": 40})
    manifest = read_manifest(out)
    assert manifest["index_version"] == "vtest" and manifest["chunk_size"] == 40
    reloaded = FaissIndex.load(out)
    assert reloaded.count(Scope.IT) == index.count(Scope.IT)


def test_ingest_reports_excluded_files(corpus: Path, embedder):
    (corpus / "it" / "vide.md").write_text("", encoding="utf-8")
    (corpus / "it" / "zz_copie_vpn.md").write_text(
        (corpus / "it" / "vpn.md").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (corpus / "it" / "image.png").write_bytes(b"\x89PNG")
    (corpus / "public" / "mauvais_scope.md").write_text(
        "---\ntitle: X\ndoc_id: RH-999\nscope: rh\n---\n# A\n\ntexte", encoding="utf-8"
    )
    index = FaissIndex(dims=embedder.dims, index_version="v2")
    report = ingest(
        list_sources(corpus),
        parser_for=parser_for,
        embedder=embedder,
        index=index,
        chunk_size=40,
        chunk_overlap=5,
        front_matter_for=front_matter,
    )
    causes = {i.file: i.cause for i in report.issues}
    assert causes["vide.md"] == "empty file"
    assert causes["zz_copie_vpn.md"] == "duplicate of vpn.md"
    assert causes["image.png"] == "unsupported extension"
    assert "scope 'rh' != folder scope 'public'" in causes["mauvais_scope.md"]
    assert report.n_documents == 3


def test_sanitize_file_name():
    assert sanitize_file_name("Guide VPN (v2).pdf") == "Guide_VPN_v2_.pdf".replace(
        "_.pdf", "_.pdf"
    )
    assert sanitize_file_name("../../etc/passwd") == "etc_passwd"


def test_rebuilding_snapshot_removes_old_scopes(built_index, embedder, tmp_path):
    old, _ = built_index
    out = old.save(tmp_path / "idx")
    rebuilt = FaissIndex(dims=embedder.dims, index_version="vnew")
    rebuilt.save(out)
    loaded = FaissIndex.load(out)
    assert loaded.search(embedder.embed(["congés"])[0], set(Scope), 10) == []
    assert not list(out.glob("*.faiss")) and not list(out.glob("*.jsonl"))


def _without_checksums(out):
    """Turn a snapshot into the pre-checksum format, to exercise the structural checks."""
    import json

    manifest = read_manifest(out)
    manifest.pop("files"), manifest.pop("snapshot_sha256")
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return out


def test_snapshot_records_checksums_and_verifies_them(built_index, tmp_path):
    index, _ = built_index
    out = index.save(tmp_path / "idx")
    manifest = read_manifest(out)
    assert set(manifest["files"]) == {
        f"{s.value}.{ext}" for s in Scope for ext in ("faiss", "jsonl")
    }
    assert len(manifest["snapshot_sha256"]) == 64
    assert FaissIndex.load(out).snapshot_sha256 == manifest["snapshot_sha256"]
    # Same content, same identifier.
    assert index.save(tmp_path / "again").name and (
        read_manifest(tmp_path / "again")["snapshot_sha256"]
        == manifest["snapshot_sha256"]
    )


def test_loading_snapshot_rejects_a_tampered_file(built_index, tmp_path):
    index, _ = built_index
    out = index.save(tmp_path / "idx")
    with (out / "public.jsonl").open("a", encoding="utf-8") as f:
        f.write("\n")
    with pytest.raises(ValueError, match=r"checksum mismatch for \['public.jsonl'\]"):
        FaissIndex.load(out)


def test_snapshot_without_checksums_still_loads(built_index, tmp_path):
    index, _ = built_index
    out = _without_checksums(index.save(tmp_path / "idx"))
    assert FaissIndex.load(out).snapshot_sha256 is None


def test_loading_snapshot_rejects_missing_scope_file(built_index, tmp_path):
    index, _ = built_index
    out = index.save(tmp_path / "idx")
    (out / "rh.faiss").unlink()
    with pytest.raises(ValueError, match="checksum mismatch"):
        FaissIndex.load(out)
    with pytest.raises(RuntimeError):
        FaissIndex.load(_without_checksums(out))


def test_loading_snapshot_rejects_wrong_manifest_count(built_index, tmp_path):
    import json

    index, _ = built_index
    out = index.save(tmp_path / "idx")
    manifest = read_manifest(out)
    manifest["chunks_per_scope"]["rh"] += 1
    (out / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="count mismatch"):
        FaissIndex.load(out)


def test_index_rejects_chunks_from_another_scope(built_index, embedder):
    index, _ = built_index
    vector = embedder.embed(["congés"])[0]
    chunk = index.search(vector, {Scope.RH}, 1)[0].chunk
    with pytest.raises(ValueError, match="chunk scope"):
        index.add(Scope.PUBLIC, [chunk], [vector])


def test_loading_snapshot_rejects_misclassified_chunks(built_index, tmp_path):
    index, _ = built_index
    out = _without_checksums(index.save(tmp_path / "idx"))
    path = out / "rh.jsonl"
    path.write_text(
        path.read_text(encoding="utf-8").replace('"scope":"rh"', '"scope":"public"'),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="scope mismatch"):
        FaissIndex.load(out)
