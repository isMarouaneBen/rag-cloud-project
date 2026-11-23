from pathlib import Path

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
    assert [s[0] for s in sections] == ["section Congés annuels", "section Grille des primes"]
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
    assert sanitize_file_name("Guide VPN (v2).pdf") == "Guide_VPN_v2_.pdf".replace("_.pdf", "_.pdf")
    assert sanitize_file_name("../../etc/passwd") == "etc_passwd"
