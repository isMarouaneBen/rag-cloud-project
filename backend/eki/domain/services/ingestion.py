"""Ingestion use case (§4.2):

import -> parse -> clean -> chunk -> embed -> group by scope -> index -> manifest + report.

Every excluded input ends up in the IngestionReport (file, cause, status). Nothing is silently
dropped: empty files, duplicate content, unsupported types, oversize files, PDFs without text.
"""

import hashlib
import re
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path

from eki.domain.chunking import clean, split_text
from eki.domain.models import Chunk, DocumentMeta, IngestionIssue, IngestionReport, Scope
from eki.domain.ports import DocumentParserPort, EmbedderPort, VectorIndexPort

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_file_name(name: str) -> str:
    return _SAFE_NAME.sub("_", name).strip("._") or "document"


def new_index_version(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("v%Y%m%d-%H%M%S")


def ingest(
    sources: Iterable[tuple[Scope, Path]],
    *,
    parser_for: Callable[[Path], DocumentParserPort | None],
    embedder: EmbedderPort,
    index: VectorIndexPort,
    chunk_size: int,
    chunk_overlap: int,
    max_file_mb: int = 10,
    doc_id_for: Callable[[Scope, Path, dict], str] | None = None,
    front_matter_for: Callable[[Path], dict] | None = None,
    source_ref_prefix: str = "",
) -> IngestionReport:
    report = IngestionReport(index_version=index.index_version)
    seen_hashes: dict[str, str] = {}
    seen_ids: set[str] = set()
    per_scope: dict[Scope, tuple[list[Chunk], list[str]]] = {s: ([], []) for s in Scope}

    for scope, path in sources:
        parser = parser_for(path)
        if parser is None:
            report.issues.append(IngestionIssue(file=path.name, cause="unsupported extension"))
            continue
        if path.stat().st_size > max_file_mb * 1024 * 1024:
            report.issues.append(
                IngestionIssue(file=path.name, cause=f"larger than {max_file_mb} MB")
            )
            continue
        raw = path.read_bytes()
        if not raw.strip():
            report.issues.append(IngestionIssue(file=path.name, cause="empty file"))
            continue
        content_hash = hashlib.sha256(raw).hexdigest()
        if content_hash in seen_hashes:
            report.issues.append(
                IngestionIssue(file=path.name, cause=f"duplicate of {seen_hashes[content_hash]}")
            )
            continue

        try:
            sections = parser.parse(path)
        except Exception as exc:  # noqa: BLE001 - every parser failure must land in the report
            report.issues.append(
                IngestionIssue(file=path.name, cause=f"parse error: {exc}", status="error")
            )
            continue
        sections = [(label, clean(text)) for label, text in sections]
        sections = [(label, text) for label, text in sections if text]
        if not sections:
            report.issues.append(IngestionIssue(file=path.name, cause="no extractable text"))
            continue

        meta_fm = front_matter_for(path) if front_matter_for else {}
        doc_id = (doc_id_for or _default_doc_id)(scope, path, meta_fm)
        if doc_id in seen_ids:
            report.issues.append(
                IngestionIssue(file=path.name, cause=f"doc_id {doc_id} already used")
            )
            continue
        fm_scope = meta_fm.get("scope")
        if fm_scope and fm_scope != scope.value:
            report.issues.append(
                IngestionIssue(
                    file=path.name,
                    cause=f"front-matter scope '{fm_scope}' != folder scope '{scope.value}'",
                )
            )
            continue
        title = str(meta_fm.get("title") or path.stem.replace("_", " ").replace("-", " "))

        chunks: list[Chunk] = []
        for label, text in sections:
            for piece in split_text(text, chunk_size, chunk_overlap):
                chunks.append(
                    Chunk(
                        chunk_id=f"{doc_id}#{len(chunks):03d}",
                        doc_id=doc_id,
                        title=title,
                        scope=scope,
                        text=piece,
                        page_or_section=label,
                        position=len(chunks),
                    )
                )
        seen_hashes[content_hash] = path.name
        seen_ids.add(doc_id)
        report.documents.append(
            DocumentMeta(
                doc_id=doc_id,
                title=title,
                scope=scope,
                file_name=sanitize_file_name(path.name),
                source_ref=f"{source_ref_prefix}{scope.value}/{path.name}",
                content_hash=content_hash,
                index_version=index.index_version,
                n_chunks=len(chunks),
            )
        )
        per_scope[scope][0].extend(chunks)
        per_scope[scope][1].extend(c.text for c in chunks)

    for scope, (chunks, texts) in per_scope.items():
        if chunks:
            index.add(scope, chunks, embedder.embed(texts))
        report.chunks_per_scope[scope.value] = len(chunks)
    return report


def _default_doc_id(scope: Scope, path: Path, front_matter: dict) -> str:
    if front_matter.get("doc_id"):
        return str(front_matter["doc_id"])
    return f"{scope.value.upper()}-{sanitize_file_name(path.stem)}"
