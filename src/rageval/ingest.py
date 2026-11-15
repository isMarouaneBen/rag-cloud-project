"""Ingestion: load the raw corpus, split it into chunks, embed and persist into Chroma.

Implemented after the corpus decision (see docs/PROPOSAL.md, section 9).
"""

from typing import Any


def ingest(config: dict[str, Any]) -> int:
    """Build the vector store for `config["corpus"]`. Returns the number of chunks indexed."""
    raise NotImplementedError("ingest: waiting for corpus decision (deadline 2026-11-19)")
