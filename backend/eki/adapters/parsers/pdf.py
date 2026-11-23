"""PDF parser (text layer only, no OCR): one section per page."""

from pathlib import Path

from pypdf import PdfReader


class PdfParser:
    extensions = (".pdf",)

    def parse(self, path: Path) -> list[tuple[str, str]]:
        reader = PdfReader(str(path))
        out: list[tuple[str, str]] = []
        for i, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                out.append((f"page {i}", text))
        return out
