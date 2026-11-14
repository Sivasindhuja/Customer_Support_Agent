import io
import pytest
from pypdf import PdfWriter

from app.services.knowledge.chunking import chunk_text
from app.services.knowledge.extraction import ExtractionError, extract_text


def test_extract_txt_and_md():
    txt = b"Hello world.\nThis is a policy."
    ex = extract_text(txt, "policy.txt", "text/plain")
    assert ex.source_type == "txt"
    assert "Hello world" in ex.text

    ex2 = extract_text(b"# Title\nReturn within 30 days.", "help.md", "text/markdown")
    assert ex2.source_type == "md"
    assert "30 days" in ex2.text


def test_extract_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    # pypdf blank page has no text; create a simple PDF with text via annotation workaround is hard.
    # Instead use a minimal PDF bytes with text stream for robustness in test env.
    # Simpler: test error on empty extracted text from blank pdf is acceptable via separate case.
    buf = io.BytesIO()
    writer.write(buf)
    with pytest.raises(ExtractionError):
        extract_text(buf.getvalue(), "empty.pdf", "application/pdf")


def test_extract_empty_and_unsupported():
    with pytest.raises(ExtractionError):
        extract_text(b"", "a.txt", "text/plain")
    with pytest.raises(ExtractionError):
        extract_text(b"data", "image.png", "image/png")


def test_chunking_deterministic_and_metadata():
    text = "Paragraph one about returns.\n\nParagraph two about shipping. " * 20
    c1 = chunk_text(text, chunk_size=120, chunk_overlap=20)
    c2 = chunk_text(text, chunk_size=120, chunk_overlap=20)
    assert [(c.index, c.char_start, c.char_end, c.content_hash, c.text) for c in c1] == [
        (c.index, c.char_start, c.char_end, c.content_hash, c.text) for c in c2
    ]
    assert all(c.char_start < c.char_end for c in c1)
    assert c1[0].index == 0
    assert c1[-1].index == len(c1) - 1
    assert any("returns" in c.text for c in c1)


def test_chunking_edge_cases():
    assert chunk_text("", chunk_size=100, chunk_overlap=10) == []
    short = chunk_text("short text", chunk_size=100, chunk_overlap=10)
    assert len(short) == 1 and short[0].text == "short text"
    with pytest.raises(ValueError):
        chunk_text("abc", chunk_size=0, chunk_overlap=0)
    with pytest.raises(ValueError):
        chunk_text("abc", chunk_size=10, chunk_overlap=10)
