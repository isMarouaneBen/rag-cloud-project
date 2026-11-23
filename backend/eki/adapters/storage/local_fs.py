"""Corpus source on the local file system: data/corpus/<scope>/<file>.

The Azure Blob adapter (J11) will expose the same `list_sources()` contract after syncing
the container to a temporary directory.
"""

from collections.abc import Iterator
from pathlib import Path

from eki.domain.models import Scope


def list_sources(corpus_dir: Path) -> Iterator[tuple[Scope, Path]]:
    """Yield (scope, path) for every regular file under a scope folder, sorted for determinism."""
    for scope in Scope:
        folder = corpus_dir / scope.value
        if not folder.is_dir():
            continue
        for path in sorted(p for p in folder.iterdir() if p.is_file()):
            if path.name.startswith(".") or path.name.lower() == "readme.md":
                continue
            yield scope, path
