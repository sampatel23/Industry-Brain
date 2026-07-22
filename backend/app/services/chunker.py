"""
Paragraph-aware PDF chunker.

Design rules (from PROJECT.md Section 6.1):
  - Prefer paragraph/section boundaries over fixed token windows.
  - Never split inside a numbered procedure.
  - Every chunk carries a page number.
"""

from __future__ import annotations

import re

import fitz  # PyMuPDF

from app.config import get_settings
from app.models import Chunk

# ── Patterns ─────────────────────────────────────────────────────

# Matches the start of a numbered list item: "1.", "2)", "(a)", "•", "-"
_NUMBERED_RE = re.compile(
    r"^\s*(?:\d{1,3}[\.\)]\s|[a-z][\.\)]\s|\([a-z0-9]+\)\s|[•\-]\s)",
    re.MULTILINE,
)

# Section headers: all-caps line, or line starting with "Section", "Chapter", etc.
_SECTION_HEADER_RE = re.compile(
    r"^(?:[A-Z][A-Z\s\-&]{4,}$|(?:Section|Chapter|Part|APPENDIX|Article)\s)",
    re.MULTILINE,
)

# Paragraph boundaries: two or more consecutive newlines
_PARA_SPLIT_RE = re.compile(r"\n{2,}")


def _approx_token_count(text: str) -> int:
    """Rough token estimate — 1 token ≈ 4 chars for English text."""
    return len(text) // 4


def _is_inside_numbered_sequence(block: str) -> bool:
    """True if the block is predominantly a numbered/bulleted list."""
    lines = block.strip().splitlines()
    if len(lines) < 2:
        return False
    numbered_lines = sum(1 for line in lines if _NUMBERED_RE.match(line))
    return numbered_lines / len(lines) > 0.4


def _split_into_paragraphs(page_text: str) -> list[str]:
    """
    Split page text into paragraph-level blocks.

    Uses double-newline boundaries first, then section headers as
    secondary split points.
    """
    # First pass: split on paragraph boundaries (double newlines)
    blocks = _PARA_SPLIT_RE.split(page_text)

    # Second pass: split large blocks on section headers
    refined: list[str] = []
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        # If block is very large AND has section headers, split on them
        if _approx_token_count(block) > get_settings().CHUNK_SOFT_LIMIT:
            parts = _SECTION_HEADER_RE.split(block)
            # Re-attach headers to their content
            headers = _SECTION_HEADER_RE.findall(block)
            for i, part in enumerate(parts):
                part = part.strip()
                if not part:
                    continue
                if i > 0 and i - 1 < len(headers):
                    part = headers[i - 1].strip() + "\n" + part
                refined.append(part)
        else:
            refined.append(block)

    return refined


def chunk_pdf(pdf_bytes: bytes, source_file: str) -> list[Chunk]:
    """
    Extract and chunk a PDF into paragraph-aware chunks.

    Returns a list of Chunk objects with page numbers, source file,
    and sequential chunk indices.
    """
    settings = get_settings()
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    chunks: list[Chunk] = []
    chunk_index = 0
    carry_over = ""        # Text that continues from a previous page
    carry_over_page = 1    # Page number of the carry-over start

    for page_num in range(len(doc)):
        page = doc[page_num]
        page_text = page.get_text("text")
        if not page_text.strip():
            continue

        paragraphs = _split_into_paragraphs(page_text)

        for para in paragraphs:
            if not para.strip():
                continue

            working_text = (carry_over + "\n\n" + para).strip() if carry_over else para
            working_page = carry_over_page if carry_over else page_num + 1

            tokens = _approx_token_count(working_text)

            # If this is a numbered sequence, keep it intact even if oversized
            if _is_inside_numbered_sequence(working_text) and tokens <= settings.CHUNK_HARD_LIMIT:
                carry_over = working_text
                carry_over_page = working_page
                continue

            if tokens <= settings.CHUNK_SOFT_LIMIT:
                # Small enough — accumulate into carry_over
                carry_over = working_text
                carry_over_page = working_page
            elif tokens <= settings.CHUNK_HARD_LIMIT:
                # Within hard limit — emit as a chunk
                chunks.append(Chunk(
                    text=working_text,
                    page_number=working_page,
                    source_file=source_file,
                    chunk_index=chunk_index,
                ))
                chunk_index += 1
                carry_over = ""
            else:
                # Exceeds hard limit — flush carry_over first if it exists,
                # then force-split the oversized paragraph by sentences.
                if carry_over and carry_over != working_text:
                    chunks.append(Chunk(
                        text=carry_over,
                        page_number=carry_over_page,
                        source_file=source_file,
                        chunk_index=chunk_index,
                    ))
                    chunk_index += 1
                    carry_over = ""
                    working_text = para
                    working_page = page_num + 1

                for sub_chunk in _force_split(working_text, settings.CHUNK_SOFT_LIMIT):
                    chunks.append(Chunk(
                        text=sub_chunk,
                        page_number=working_page,
                        source_file=source_file,
                        chunk_index=chunk_index,
                    ))
                    chunk_index += 1

    # Flush any remaining carry-over
    if carry_over.strip():
        chunks.append(Chunk(
            text=carry_over.strip(),
            page_number=carry_over_page,
            source_file=source_file,
            chunk_index=chunk_index,
        ))

    doc.close()
    return chunks


def _force_split(text: str, target_tokens: int) -> list[str]:
    """
    Last-resort split for text exceeding the hard limit.
    Splits on sentence boundaries (period + space/newline).
    """
    sentences = re.split(r"(?<=[.!?])\s+", text)
    sub_chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for sentence in sentences:
        s_len = _approx_token_count(sentence)
        if current_len + s_len > target_tokens and current:
            sub_chunks.append(" ".join(current))
            current = []
            current_len = 0
        current.append(sentence)
        current_len += s_len

    if current:
        sub_chunks.append(" ".join(current))

    return sub_chunks
