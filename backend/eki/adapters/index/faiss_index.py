"""FAISS vector index: one IndexFlatIP per scope, stored as a read-only snapshot directory.

Layout of an index directory:
    manifest.json      index_version, embedding model, dims, chunking params, documents per scope,
                       SHA-256 of every FAISS/JSONL file and their combined snapshot_sha256
    <scope>.faiss      FAISS binary (only for scopes that have chunks)
    <scope>.jsonl      one Chunk per line, same order as the FAISS ids

`load` re-hashes the files listed in the manifest and refuses any difference. Snapshots written
before checksums existed (no `files` key) still load, with snapshot_sha256 = None.
"""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import faiss
import numpy as np

from eki.domain.models import Chunk, Scope, ScoredChunk

MANIFEST = "manifest.json"
SNAPSHOT_SUFFIXES = (".faiss", ".jsonl")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def snapshot_checksums(directory: Path) -> dict[str, str]:
    """SHA-256 of every FAISS/JSONL file of a snapshot, by file name."""
    return {
        p.name: file_sha256(p)
        for p in sorted(directory.iterdir())
        if p.is_file() and p.suffix in SNAPSHOT_SUFFIXES
    }


def snapshot_digest(checksums: dict[str, str]) -> str:
    """One identifier for the whole snapshot content (order-independent)."""
    lines = "".join(f"{name} {sha}\n" for name, sha in sorted(checksums.items()))
    return hashlib.sha256(lines.encode()).hexdigest()


class FaissIndex:
    def __init__(self, dims: int, index_version: str) -> None:
        self.dims = dims
        self.index_version = index_version
        self.snapshot_sha256: str | None = None
        self._indexes: dict[Scope, faiss.IndexFlatIP] = {}
        self._chunks: dict[Scope, list[Chunk]] = {}

    # -- write --------------------------------------------------------------------------------
    def add(
        self, scope: Scope, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]
    ) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        if any(c.scope != scope for c in chunks):
            raise ValueError(f"chunk scope does not match index scope {scope}")
        if not chunks:
            return
        arr = np.asarray(vectors, dtype=np.float32)
        if arr.shape[1] != self.dims:
            raise ValueError(f"vector dims {arr.shape[1]} != index dims {self.dims}")
        idx = self._indexes.setdefault(scope, faiss.IndexFlatIP(self.dims))
        idx.add(arr)
        self._chunks.setdefault(scope, []).extend(chunks)

    def save(self, directory: Path, extra_manifest: dict[str, Any] | None = None) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        for scope in Scope:
            if scope not in self._indexes:
                (directory / f"{scope.value}.faiss").unlink(missing_ok=True)
                (directory / f"{scope.value}.jsonl").unlink(missing_ok=True)
        for scope, idx in self._indexes.items():
            faiss.write_index(idx, str(directory / f"{scope.value}.faiss"))
            with (directory / f"{scope.value}.jsonl").open("w", encoding="utf-8") as f:
                for c in self._chunks[scope]:
                    f.write(c.model_dump_json() + "\n")
        files = snapshot_checksums(directory)
        self.snapshot_sha256 = snapshot_digest(files)
        manifest = {
            "index_version": self.index_version,
            "dims": self.dims,
            "chunks_per_scope": {s.value: self.count(s) for s in Scope},
            **(extra_manifest or {}),
            "files": files,
            "snapshot_sha256": self.snapshot_sha256,
        }
        (directory / MANIFEST).write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
        )
        return directory

    # -- read ---------------------------------------------------------------------------------
    @classmethod
    def load(cls, directory: Path) -> "FaissIndex":
        manifest = read_manifest(directory)
        self = cls(dims=int(manifest["dims"]), index_version=str(manifest["index_version"]))
        if "files" in manifest:
            actual = snapshot_checksums(directory)
            if actual != manifest["files"]:
                changed = sorted(set(actual.items()) ^ set(manifest["files"].items()))
                names = sorted({name for name, _ in changed})
                raise ValueError(f"index integrity error: checksum mismatch for {names}")
            if snapshot_digest(actual) != manifest.get("snapshot_sha256"):
                raise ValueError("index integrity error: snapshot_sha256 mismatch")
            self.snapshot_sha256 = manifest["snapshot_sha256"]
        for scope in Scope:
            expected = manifest["chunks_per_scope"][scope.value]
            if expected == 0:
                continue
            fpath = directory / f"{scope.value}.faiss"
            self._indexes[scope] = faiss.read_index(str(fpath))
            with (directory / f"{scope.value}.jsonl").open(encoding="utf-8") as f:
                self._chunks[scope] = [
                    Chunk.model_validate_json(line) for line in f if line.strip()
                ]
            if not (self._indexes[scope].ntotal == len(self._chunks[scope]) == expected):
                raise ValueError(f"index integrity error for scope {scope}: count mismatch")
            if self._indexes[scope].d != self.dims:
                raise ValueError(f"index integrity error for scope {scope}: dimension mismatch")
            if any(c.scope != scope for c in self._chunks[scope]):
                raise ValueError(f"index integrity error for scope {scope}: scope mismatch")
        return self

    def count(self, scope: Scope) -> int:
        return self._indexes[scope].ntotal if scope in self._indexes else 0

    def chunks(self, scopes: set[Scope]) -> list[Chunk]:
        """Export the validated snapshot to build a matching lexical index."""
        return [c.model_copy(deep=True) for s in sorted(scopes) for c in self._chunks.get(s, [])]

    def search(self, vector: Sequence[float], scopes: set[Scope], k: int) -> list[ScoredChunk]:
        """Search only the requested scopes; results from several scopes are merged by score."""
        if k <= 0:
            return []
        q = np.asarray([vector], dtype=np.float32)
        hits: list[ScoredChunk] = []
        for scope in sorted(scopes):
            idx = self._indexes.get(scope)
            if idx is None or idx.ntotal == 0:
                continue
            scores, ids = idx.search(q, min(k, idx.ntotal))
            for score, i in zip(scores[0], ids[0], strict=True):
                if i < 0:
                    continue
                hits.append(ScoredChunk(chunk=self._chunks[scope][int(i)], score=float(score)))
        hits.sort(key=lambda h: (-h.score, h.chunk.chunk_id))
        return hits[:k]


def read_manifest(directory: Path) -> dict[str, Any]:
    return json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
