"""Markdown parser: optional YAML front-matter, then one section per heading."""

import re
from pathlib import Path

import yaml

_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_HEADING = re.compile(r"^(#{1,3})\s+(.*)$", re.MULTILINE)


def split_front_matter(raw: str) -> tuple[dict, str]:
    """Return (front_matter_dict, body). Front matter is optional."""
    m = _FRONT_MATTER.match(raw)
    if not m:
        return {}, raw
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        meta = {}
    return (meta if isinstance(meta, dict) else {}), raw[m.end() :]


class MarkdownParser:
    extensions = (".md", ".markdown")

    def parse(self, path: Path) -> list[tuple[str, str]]:
        _, body = split_front_matter(path.read_text(encoding="utf-8"))
        return sections_from_markdown(body)


def sections_from_markdown(body: str) -> list[tuple[str, str]]:
    """Split on headings. Section label = heading text; preamble before any heading = 'intro'."""
    positions = [(m.start(), m.end(), m.group(2).strip()) for m in _HEADING.finditer(body)]
    if not positions:
        text = body.strip()
        return [("section intro", text)] if text else []
    out: list[tuple[str, str]] = []
    intro = body[: positions[0][0]].strip()
    if intro:
        out.append(("section intro", intro))
    for i, (_, end, title) in enumerate(positions):
        nxt = positions[i + 1][0] if i + 1 < len(positions) else len(body)
        text = body[end:nxt].strip()
        if text:
            out.append((f"section {title}", f"{title}\n\n{text}"))
    return out
