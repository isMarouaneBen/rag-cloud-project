"""Plain text parser: the whole file is one section."""

from pathlib import Path


class TextParser:
    extensions = (".txt",)

    def parse(self, path: Path) -> list[tuple[str, str]]:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
        return [("section 1", text)] if text else []
