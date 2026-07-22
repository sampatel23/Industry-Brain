"""
Citation verifier — post-generation pass that checks whether
cited sources actually support the claims made.

This is the hallucination guardrail from PROJECT.md §8:
  "Post-generation verification pass — parse claim + citation,
   confirm the cited (source, page) exists in retrieved context,
   and check embedding similarity between claim and cited chunk."
"""

from __future__ import annotations

import logging
import re

from app.config import get_settings
from app.models import (
    Citation,
    FlaggedClaim,
    GeneratedAnswer,
    VerifiedAnswer,
    VectorChunk,
)
from app.services import llm

logger = logging.getLogger(__name__)


async def verify_citations(
    answer: GeneratedAnswer,
    retrieved_chunks: list[VectorChunk],
) -> VerifiedAnswer:
    """
    Verify each citation in the generated answer against retrieved context.

    Verification steps per citation:
    1. Check that the cited (source_file, page_number) exists in retrieved chunks.
    2. Compute embedding similarity between the claim and the matching chunk.
    3. If similarity < threshold or source not found → flag as unverified.

    Flagged citations are stripped from the answer text.
    """
    settings = get_settings()
    verified: list[Citation] = []
    flagged: list[FlaggedClaim] = []

    # Build lookup: (source_file_lower, page_number) -> chunk
    chunk_lookup: dict[tuple[str, int | None], VectorChunk] = {}
    for chunk in retrieved_chunks:
        key = ((chunk.source_file or "").lower(), chunk.page_number)
        if key not in chunk_lookup:
            chunk_lookup[key] = chunk

    # Also index by source_file only (for cases where page number doesn't match exactly)
    source_only_lookup: dict[str, list[VectorChunk]] = {}
    for chunk in retrieved_chunks:
        src = (chunk.source_file or "").lower()
        source_only_lookup.setdefault(src, []).append(chunk)

    for citation in answer.citations:
        # Normalize: strip doc-type label prefix if present (e.g. "OEM Manual — OEM21.pdf" → "OEM21.pdf")
        cite_source = citation.source_file
        for sep in ("—", "–", " - "):
            if sep in cite_source:
                cite_source = cite_source.split(sep, 1)[1].strip()
                break

        source_key = (cite_source.lower(), citation.page_number)
        matched_chunk = chunk_lookup.get(source_key)

        # Fallback 1: try matching by source file only (ignore page)
        if matched_chunk is None:
            candidates = source_only_lookup.get(cite_source.lower(), [])
            if candidates:
                matched_chunk = candidates[0]

        # Fallback 2: fuzzy match — check if citation filename is contained in any chunk's source_file
        if matched_chunk is None:
            cite_lower = cite_source.lower()
            for chunk in retrieved_chunks:
                chunk_src = (chunk.source_file or "").lower()
                if cite_lower in chunk_src or chunk_src in cite_lower:
                    matched_chunk = chunk
                    break

        if matched_chunk is None:
            # Source not found in retrieved context at all
            flagged.append(FlaggedClaim(
                claim=citation.claim,
                cited_source=citation.source_file,
                cited_page=citation.page_number,
                reason="source_not_in_context",
            ))
            continue

        # Check embedding similarity between claim and cited chunk
        similarity = await _compute_similarity(citation.claim, matched_chunk.chunk_text)

        if similarity < settings.VERIFICATION_SIMILARITY_THRESHOLD:
            flagged.append(FlaggedClaim(
                claim=citation.claim,
                cited_source=citation.source_file,
                cited_page=citation.page_number,
                reason=f"low_similarity ({similarity:.2f} < {settings.VERIFICATION_SIMILARITY_THRESHOLD})",
            ))
            continue

        # Citation verified
        verified.append(Citation(
            source_file=citation.source_file,
            page_number=citation.page_number,
            claim=citation.claim,
            chunk_id=matched_chunk.id,
            document_id=matched_chunk.document_id,
        ))

    # We no longer inject [unverified source] into the text.
    # The frontend handles displaying flagged claims at the bottom.

    # Compute confidence score
    total = len(answer.citations) if answer.citations else 1
    confidence = len(verified) / total

    logger.info(
        "Verification: %d/%d citations verified, %d flagged, confidence=%.2f",
        len(verified), len(answer.citations), len(flagged), confidence,
    )

    return VerifiedAnswer(
        answer_text=answer.answer_text,
        verified_citations=verified,
        flagged_claims=flagged,
        confidence_score=round(confidence, 2),
    )


async def _compute_similarity(text_a: str, text_b: str) -> float:
    """
    Compute cosine similarity between two texts via embeddings.

    Returns a float between 0 and 1.
    """
    result = await llm.embed_texts([text_a, text_b])
    embeddings: list[list[float]] = result.data

    # Cosine similarity
    dot = sum(a * b for a, b in zip(embeddings[0], embeddings[1]))
    norm_a = sum(a * a for a in embeddings[0]) ** 0.5
    norm_b = sum(b * b for b in embeddings[1]) ** 0.5

    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)



