"""Document parsers: one adapter per file type, all implementing DocumentParserPort."""

from pathlib import Path

from eki.adapters.parsers.markdown import MarkdownParser
from eki.adapters.parsers.pdf import PdfParser
from eki.adapters.parsers.text import TextParser
from eki.domain.ports import DocumentParserPort

_PARSERS: list[DocumentParserPort] = [MarkdownParser(), TextParser(), PdfParser()]


def parser_for(path: Path) -> DocumentParserPort | None:
    ext = path.suffix.lower()
    for p in _PARSERS:
        if ext in p.extensions:
            return p
    return None


def supported_extensions() -> tuple[str, ...]:
    return tuple(ext for p in _PARSERS for ext in p.extensions)
