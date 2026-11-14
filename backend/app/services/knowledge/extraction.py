from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Optional, Tuple

from pypdf import PdfReader


SUPPORTED_EXTENSIONS = {".txt": "txt", ".md": "md", ".markdown": "md", ".pdf": "pdf"}
SUPPORTED_MIME_TYPES = {
    "text/plain": "txt",
    "text/markdown": "md",
    "text/x-markdown": "md",
    "application/pdf": "pdf",
    # some browsers upload .md as octet-stream; we also allow by extension
    "application/octet-stream": None,
}


@dataclass
class ExtractedDocument:
    text: str
    source_type: str
    title: str
    metadata: dict


class ExtractionError(Exception):
    pass


def detect_source_type(filename: str, content_type: Optional[str]) -> str:
    name = (filename or "").lower()
    for ext, st in SUPPORTED_EXTENSIONS.items():
        if name.endswith(ext):
            return st
    ct = (content_type or "").lower().split(";")[0].strip()
    if ct in SUPPORTED_MIME_TYPES and SUPPORTED_MIME_TYPES[ct]:
        return SUPPORTED_MIME_TYPES[ct]
    if ct.startswith("text/") and not name.endswith(".pdf"):
        # treat generic text as txt/markdown-ish; prefer extension earlier
        return "md" if name.endswith(".md") else "txt"
    raise ExtractionError(f"Unsupported document type for file '{filename}' ({content_type})")


def extract_text(content: bytes, filename: str, content_type: Optional[str] = None) -> ExtractedDocument:
    if not content:
        raise ExtractionError("Empty document")
    source_type = detect_source_type(filename, content_type)
    title = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1] or "Untitled"

    try:
        if source_type in {"txt", "md"}:
            text = _decode_text(content)
        elif source_type == "pdf":
            text = _extract_pdf(content)
        else:
            raise ExtractionError(f"Unsupported source type: {source_type}")
    except ExtractionError:
        raise
    except Exception as e:
        raise ExtractionError(f"Failed to extract document: {e}") from e

    text = text.strip()
    if not text:
        raise ExtractionError("Extracted document is empty")

    meta = {
        "filename": title,
        "source_type": source_type,
        "char_count": len(text),
    }
    return ExtractedDocument(text=text, source_type=source_type, title=title, metadata=meta)


def _decode_text(content: bytes) -> str:
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _extract_pdf(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    parts = []
    for page in reader.pages:
        try:
            t = page.extract_text() or ""
        except Exception as e:
            raise ExtractionError(f"Corrupted or unreadable PDF page: {e}") from e
        if t:
            parts.append(t)
    return "\n\n".join(parts).strip()
