"""
Entity extractor — identifies asset tags, intents, and safety keywords
from the user's natural-language query.

This is Step 1 + 2 of the query orchestration flow (PROJECT.md §7).
"""

from __future__ import annotations

import json
import logging
import re

from app.models import Intent, QueryEntities
from app.rag.prompts import ENTITY_EXTRACTION_PROMPT
from app.services import llm

logger = logging.getLogger(__name__)

# Regex fallback for asset tag patterns: e.g. P-101, PT-101, QR-76429, FIT-100A
_ASSET_TAG_RE = re.compile(r"\b([A-Z]-\d{2,6}[A-Z]?|[A-Z]{2,5}-\d{2,6}[A-Z]?)\b")

# Safety keywords that trigger regulatory document boosting
_SAFETY_KEYWORDS = frozenset({
    "electrical", "pressure", "confined", "space", "lockout", "tagout",
    "ppe", "hazard", "isolate", "isolation", "dismantle", "permit",
    "safety", "legal", "regulation", "compliance", "act", "section",
    "dangerous", "explosive", "toxic", "voltage", "energized",
})


async def extract_query_entities(query: str) -> QueryEntities:
    """
    Extract asset tags, intents, and safety-keyword presence from a query.

    Uses an LLM call with regex fallback for asset tags.
    """
    asset_tags: list[str] = []
    intents: list[Intent] = []
    has_safety: bool = False

    # Run LLM extraction (fall back cleanly to regex/keyword rules on API errors)
    try:
        result = await llm.chat_completion(
            system_prompt=ENTITY_EXTRACTION_PROMPT,
            user_prompt=query,
            temperature=0.0,  # Deterministic extraction
        )
        raw: str = result.data

        # Strip markdown fences if the model wraps output
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1].rsplit("```", 1)[0]
        parsed = json.loads(raw)

        asset_tags = parsed.get("asset_tags", [])
        has_safety = parsed.get("has_safety_keywords", False)

        for intent_str in parsed.get("intents", []):
            try:
                intents.append(Intent(intent_str))
            except ValueError:
                continue

    except Exception as e:
        logger.warning("LLM entity extraction failed: %s — falling back to regex/keywords", e)

    # Navigation keyword heuristic fallback when LLM extraction fails
    query_lower = query.lower()
    if not intents and any(
        kw in query_lower for kw in ("locate", "where is", "find ", "show ", "highlight", "position")
    ):
        intents.append(Intent.NAVIGATION)

    # Regex fallback: catch asset tags the LLM might have missed
    regex_tags = _ASSET_TAG_RE.findall(query.upper())
    for tag in regex_tags:
        if tag not in asset_tags:
            asset_tags.append(tag)

    # Keyword-based safety detection as fallback/supplement
    if not has_safety:
        has_safety = any(kw in query_lower for kw in _SAFETY_KEYWORDS)

    # Default intent if nothing extracted
    if not intents:
        intents = [Intent.GENERAL]

    logger.info(
        "Extracted entities — tags=%s, intents=%s, safety=%s",
        asset_tags, [i.value for i in intents], has_safety,
    )

    return QueryEntities(
        asset_tags=asset_tags,
        intents=intents,
        has_safety_keywords=has_safety,
    )
