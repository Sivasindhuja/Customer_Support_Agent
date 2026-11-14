from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import List


@dataclass
class Chunk:
    index: int
    text: str
    char_start: int
    char_end: int
    content_hash: str


def _normalize_text(text: str) -> str:
    # Normalize line endings and collapse excessive whitespace while preserving paragraph breaks.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk_text(text: str, chunk_size: int = 500, chunk_overlap: int = 50) -> List[Chunk]:
    """Deterministic chunking over character windows with boundary preference.

    - chunk_size/chunk_overlap are in characters.
    - Attempts to break on paragraph/sentence/space boundaries near window end.
    - Returns stable chunks for same input/config.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be > 0")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and < chunk_size")

    norm = _normalize_text(text)
    if not norm:
        return []

    chunks: List[Chunk] = []
    start = 0
    n = len(norm)
    idx = 0
    while start < n:
        hard_end = min(start + chunk_size, n)
        end = hard_end
        if hard_end < n:
            # prefer boundary in latter part of window
            window = norm[start:hard_end]
            candidates = []
            for sep in ["\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " "]:
                pos = window.rfind(sep)
                if pos != -1 and pos >= int(chunk_size * 0.6):
                    candidates.append(pos + len(sep))
            if candidates:
                end = start + max(candidates)
        chunk_str = norm[start:end].strip()
        if chunk_str:
            h = hashlib.sha256(chunk_str.encode("utf-8")).hexdigest()
            chunks.append(Chunk(index=idx, text=chunk_str, char_start=start, char_end=end, content_hash=h))
            idx += 1
        if end >= n:
            break
        next_start = end - chunk_overlap
        if next_start <= start:
            next_start = end
        start = next_start
    # reindex to be contiguous
    for i, c in enumerate(chunks):
        c.index = i
    return chunks
