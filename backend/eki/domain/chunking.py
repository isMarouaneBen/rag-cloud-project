"""Text segmentation. Pure functions; tokens are approximated by whitespace-separated words.

`chunk_size` and `overlap` are expressed in words (close to tokens for French prose).
"""

import re

_WS = re.compile(r"\s+")


def clean(text: str) -> str:
    """Normalise whitespace, drop control characters, keep paragraph breaks."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch in "\n\t" or ord(ch) >= 32)
    paragraphs = [_WS.sub(" ", p).strip() for p in re.split(r"\n{2,}", text)]
    return "\n\n".join(p for p in paragraphs if p)


def split_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Split into windows of `chunk_size` words sharing `overlap` words with the previous one."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be > 0")
    if not 0 <= overlap < chunk_size:
        raise ValueError("overlap must satisfy 0 <= overlap < chunk_size")
    words = text.split()
    if not words:
        return []
    step = chunk_size - overlap
    chunks: list[str] = []
    start = 0
    while True:
        chunks.append(" ".join(words[start : start + chunk_size]))
        if start + chunk_size >= len(words):
            return chunks
        start += step
