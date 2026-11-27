"""
Generator — calls the LLM with citation-constrained system prompt
and the bundled context to produce an answer.

This is Step 7 of the query orchestration flow (PROJECT.md §7).
"""

from __future__ import annotations

import logging
import re

from app.models import Citation, GeneratedAnswer
from app.rag.prompts import SYSTEM_PROMPT
from app.services import llm

logger = logging.getLogger(__name__)

# Matches any bracketed [Source: ...] block (including multi-source/multi-page variants)
_BRACKET_CITATION_RE = re.compile(r"\[([^\[\]]*Source:[^\[\]]+)\]", re.IGNORECASE)
_SINGLE_SOURCE_RE = re.compile(
    r"Source:\s*([^,\];]+?),\s*Page\s*(\d+(?:\s*,\s*(?:Page\s*)?\d+)*)",
    re.IGNORECASE,
)

def _normalize_source_file(raw_source: str) -> str:
    """
    Normalize a source file name from a citation.
    
    The context builder formats sources as 'OEM Manual — OEM21.pdf'
    but the chunk's source_file is just 'OEM21.pdf'. Strip the
    doc type label prefix if present.
    """
    # Handle 'DocType — filename.pdf' format
    if '—' in raw_source:
        raw_source = raw_source.split('—', 1)[1].strip()
    elif '–' in raw_source:  # en-dash variant
        raw_source = raw_source.split('–', 1)[1].strip()
    elif ' - ' in raw_source:  # regular dash with spaces
        raw_source = raw_source.split(' - ', 1)[1].strip()
    return raw_source


async def generate_answer(query: str, context: str) -> GeneratedAnswer:
    """
    Generate a citation-constrained answer using the LLM.

    The system prompt enforces citation rules, safety-warning rules,
    and refusal-over-guessing behavior. Temperature is set low per
    PROJECT.md (≤ 0.2).

    Returns a GeneratedAnswer with the raw text and extracted citations.
    """
    user_prompt = (
        f"CONTEXT:\n{context}\n\n"
        f"---\n\n"
        f"QUESTION:\n{query}"
    )

    result = await llm.chat_completion(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
    )

    answer_text: str = _normalize_markdown_tables(_strip_latex_math(result.data))
    citations = _extract_citations(answer_text)

    logger.info(
        "Generated answer: %d chars, %d citations, %d ms",
        len(answer_text), len(citations), result.elapsed_ms,
    )

    return GeneratedAnswer(
        answer_text=answer_text,
        citations=citations,
    )


def _strip_latex_math(text: str) -> str:
    """Convert inline LaTeX math expressions into plain readable Unicode text."""
    if "$" not in text and "\\" not in text:
        return text

    replacements = (
        (r"\Delta", "Δ"),
        (r"\delta", "δ"),
        (r"\ge", "≥"),
        (r"\geq", "≥"),
        (r"\le", "≤"),
        (r"\leq", "≤"),
        (r"\times", "×"),
        (r"\pm", "±"),
        (r"\approx", "≈"),
        (r"\neq", "≠"),
        (r"\degree", "°"),
        (r"^\circ", "°"),
        (r"\circ", "°"),
        (r"\mu", "μ"),
        (r"\Omega", "Ω"),
    )

    def _clean_expr(expr: str) -> str:
        s = re.sub(r"\\text\{([^}]*)\}", r"\1", expr)
        s = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", s)
        for src, dst in replacements:
            s = s.replace(src, dst)
        return re.sub(r"[ \t]{2,}", " ", s).strip()

    # Replace $...$ math spans (avoid touching currency like $100)
    def _replace_dollar(match: re.Match) -> str:
        inner = match.group(1)
        if any(tok in inner for tok in ("\\", ">", "<", "=", "^", "_")):
            return _clean_expr(inner)
        return match.group(0)

    cleaned = re.sub(r"\$\$(.+?)\$\$", lambda m: _clean_expr(m.group(1)), text, flags=re.DOTALL)
    cleaned = re.sub(r"\$([^$\n]+?)\$", _replace_dollar, cleaned)
    if any(tok in cleaned for tok in (r"\text{", r"\mathrm{", r"\Delta")):
        cleaned = re.sub(r"\\text\{([^}]*)\}", r"\1", cleaned)
        cleaned = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", cleaned)
        for src, dst in replacements:
            cleaned = cleaned.replace(src, dst)
    return cleaned


_TABLE_SEPARATOR_RE = re.compile(r"\|\s*:?-{3,}:?\s*\|")
_ROW_BOUNDARY_RE = re.compile(r"\|\s+\|")


def _normalize_markdown_tables(text: str) -> str:
    """Restore line breaks when an LLM collapses a Markdown pipe table onto one line."""
    if "|" not in text:
        return text

    out_lines: list[str] = []
    for line in text.splitlines():
        if _TABLE_SEPARATOR_RE.search(line) and _ROW_BOUNDARY_RE.search(line):
            normalized = _ROW_BOUNDARY_RE.sub("|\n|", line.strip())
            if out_lines and out_lines[-1].strip():
                out_lines.append("")
            out_lines.extend(normalized.splitlines())
        else:
            out_lines.append(line)
    return "\n".join(out_lines)


def _extract_citations(answer_text: str) -> list[Citation]:
    """
    Parse all [Source: filename, Page N] citations from the answer, including
    multi-source or multi-page bracket groups.

    For each citation, captures the surrounding sentence as the 'claim'
    so the verifier can check if the source actually supports it.
    """
    citations: list[Citation] = []
    seen: set[tuple[str, int]] = set()

    for bracket_match in _BRACKET_CITATION_RE.finditer(answer_text):
        bracket_body = bracket_match.group(1)
        claim = _extract_claim_context(answer_text, bracket_match.start())

        for src_match in _SINGLE_SOURCE_RE.finditer(bracket_body):
            raw_source = src_match.group(1).strip()
            source_file = _normalize_source_file(raw_source)
            page_nums = [int(p) for p in re.findall(r"\d+", src_match.group(2))]

            for page_number in page_nums:
                key = (source_file.lower(), page_number)
                if key in seen:
                    continue
                seen.add(key)

                citations.append(Citation(
                    source_file=source_file,
                    page_number=page_number,
                    claim=claim,
                ))

    return citations


def _extract_claim_context(text: str, citation_pos: int) -> str:
    """
    Extract the sentence or bullet point containing the citation.

    Ignores decimal dots (e.g. '7.1', '4.5') and dots inside '[Source: ...]'
    filename brackets (e.g. '.pdf') so the full claim text is preserved for
    embedding verification.
    """
    # Search backwards for line start or a real sentence boundary outside brackets
    start = max(0, citation_pos - 500)
    bracket_depth = 0
    for i in range(citation_pos - 1, max(citation_pos - 500, -1), -1):
        char = text[i]
        if char == "]":
            bracket_depth += 1
            continue
        if char == "[":
            bracket_depth = max(0, bracket_depth - 1)
            continue
        if bracket_depth > 0:
            continue
        if char == "\n":
            start = i + 1
            break
        if char == "." and i < citation_pos - 2:
            prev_ch = text[i - 1] if i > 0 else ""
            next_ch = text[i + 1] if i + 1 < len(text) else ""
            # Skip decimal points (e.g. 7.1) and filename extensions (.pdf)
            if next_ch.isspace() and not (prev_ch.isdigit() and next_ch.isdigit()):
                start = i + 1
                break
        if i == 0:
            start = 0

    # Strip any leading adjacent [Source: ...] remnants if multiple brackets sit together
    raw_claim = text[start:citation_pos].strip()
    raw_claim = re.sub(r"^(?:\[[^\]]*Source:[^\]]*\]\s*)+", "", raw_claim, flags=re.IGNORECASE)

    # Include the bracket at citation_pos for traceability, stripping raw [Source: ...] during check if needed
    close_idx = text.find("]", citation_pos)
    bracket_str = text[citation_pos : close_idx + 1] if close_idx != -1 else ""
    combined = f"{raw_claim} {bracket_str}".strip() if raw_claim else bracket_str
    return combined
