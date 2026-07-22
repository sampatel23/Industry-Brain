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

# Matches: [Source: filename.pdf, Page 42]
# Also matches: [Source: OEM Manual — filename.pdf, Page 42]
_CITATION_RE = re.compile(
    r"\[Source:\s*([^,\]]+?),\s*Page\s*(\d+)\]",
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

    answer_text: str = result.data
    citations = _extract_citations(answer_text)

    logger.info(
        "Generated answer: %d chars, %d citations, %d ms",
        len(answer_text), len(citations), result.elapsed_ms,
    )

    return GeneratedAnswer(
        answer_text=answer_text,
        citations=citations,
    )


def _extract_citations(answer_text: str) -> list[Citation]:
    """
    Parse all [Source: filename, Page N] citations from the answer.

    For each citation, captures the surrounding sentence as the 'claim'
    so the verifier can check if the source actually supports it.
    """
    citations: list[Citation] = []
    seen: set[tuple[str, int]] = set()

    for match in _CITATION_RE.finditer(answer_text):
        raw_source = match.group(1).strip()
        source_file = _normalize_source_file(raw_source)
        page_number = int(match.group(2))

        # Avoid duplicate citations
        key = (source_file.lower(), page_number)
        if key in seen:
            continue
        seen.add(key)

        # Extract the surrounding sentence as the claim
        claim = _extract_claim_context(answer_text, match.start())

        citations.append(Citation(
            source_file=source_file,
            page_number=page_number,
            claim=claim,
        ))

    return citations


def _extract_claim_context(text: str, citation_pos: int) -> str:
    """
    Extract the sentence or bullet point containing the citation.

    Looks backwards from the citation position to find the start of
    the sentence (period, newline, or bullet marker).
    """
    # Search backwards for sentence start
    start = citation_pos
    for i in range(citation_pos - 1, max(citation_pos - 500, -1), -1):
        if i < 0:
            start = 0
            break
        char = text[i]
        if char in (".", "\n") and i < citation_pos - 2:
            start = i + 1
            break

    # Search forwards for sentence end (past the citation)
    end = min(citation_pos + 100, len(text))
    bracket_depth = 0
    for i in range(citation_pos, min(citation_pos + 200, len(text))):
        if text[i] == "[":
            bracket_depth += 1
        elif text[i] == "]":
            bracket_depth -= 1
            if bracket_depth <= 0:
                # Find next sentence boundary after the citation
                rest = text[i + 1 : i + 100]
                next_break = min(
                    (rest.find(c) for c in (".", "\n") if rest.find(c) >= 0),
                    default=len(rest),
                )
                end = i + 1 + next_break + 1
                break

    return text[start:end].strip()
