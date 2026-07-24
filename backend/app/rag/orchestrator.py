"""
RAG orchestrator — the main query pipeline.

Implements PROJECT.md §7 step-by-step:
  1. Entity extraction (asset tags + intents)
  2. Parallel retrieval (graph + vector)
  3. Graph-pointed chunk hydration
  4. Context building
  5. Citation-constrained generation
  6. Post-generation citation verification
  7. Coordinate lookup (deterministic, bypasses LLM)
  8. Response assembly
  9. Query logging
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

from app.db.supabase import get_supabase
from app.models import (
    CitationResponse,
    FlaggedClaimResponse,
    HighlightResponse,
    Intent,
    QueryResponse,
    VectorChunk,
)
from app.rag import (
    context_builder,
    entity_extractor,
    generator,
    graph_retriever,
    vector_retriever,
    verifier,
)

logger = logging.getLogger(__name__)


async def process_query(
    workspace_id: str,
    query: str,
    *,
    session_id: str | None = None,
    user_id: str | None = None,
) -> QueryResponse:
    """
    Full RAG pipeline: query → cited answer + diagram coordinates.

    This is the single entry point for the query endpoint. All steps
    are traced with timing for query_logs.
    """
    pipeline_start = time.perf_counter()

    # ── Step 1: Entity extraction ──
    entities = await entity_extractor.extract_query_entities(query)

    # ── Step 2: Parallel retrieval (graph + vector) ──
    retrieval_start = time.perf_counter()

    graph_task = graph_retriever.retrieve_graph_context(
        workspace_id, entities.asset_tags,
    )
    vector_task = vector_retriever.retrieve_vector_context(
        workspace_id, query, entities.intents, entities.has_safety_keywords,
    )

    graph_ctx, vector_chunks = await asyncio.gather(graph_task, vector_task)
    retrieval_ms = int((time.perf_counter() - retrieval_start) * 1000)

    # ── Step 3: Hydrate graph-pointed references ──
    graph_pointed_chunks = await vector_retriever.fetch_chunks_by_reference(
        workspace_id, graph_ctx.pointed_references,
    )

    # ── Step 4: Build context ──
    all_chunks = _deduplicate_chunks(vector_chunks, graph_pointed_chunks)
    
    # Inject fault events as dummy chunks for the verifier
    for fault in graph_ctx.faults:
        date_str = f" ({fault.event_date})" if fault.event_date else ""
        desc = fault.description or "No description"
        resolution = f" → Resolution: {fault.resolution}" if fault.resolution else ""
        chunk_text = f"- {desc}{date_str}{resolution}"
        all_chunks.append(VectorChunk(
            id=fault.id,
            document_id=fault.document_id or "",
            chunk_text=chunk_text,
            page_number=1,
            source_file=fault.source_file or "unknown_csv",
        ))

    context = context_builder.build_context(graph_ctx, vector_chunks, graph_pointed_chunks)

    # ── Step 4.5: Short-circuit for NAVIGATION with known coordinates ──
    # If the user just wants to locate an asset and we have its bounding box,
    # skip the LLM entirely — coordinates are deterministic, not generated.
    if (
        Intent.NAVIGATION in entities.intents
        and graph_ctx.highlights
        and entities.asset_tags
    ):
        doc_urls = {}
        doc_ids = list({h.document_id for h in graph_ctx.highlights})
        sb = get_supabase()
        result = sb.table("documents").select("id, storage_path").in_("id", doc_ids).execute()
        for row in result.data:
            doc_urls[row["id"]] = row["storage_path"]

        highlights = [
            HighlightResponse(
                document_id=h.document_id,
                asset_tag=h.asset_tag,
                bbox_x=h.bbox_x,
                bbox_y=h.bbox_y,
                bbox_width=h.bbox_width,
                bbox_height=h.bbox_height,
                page_number=h.page_number,
                image_width=h.image_width,
                image_height=h.image_height,
                image_url=doc_urls.get(h.document_id),
            )
            for h in graph_ctx.highlights
        ]
        tags_str = ", ".join(entities.asset_tags)
        answer_text = (
            f"I've highlighted **{tags_str}** on the P&ID diagram. "
            f"Found {len(highlights)} matching location(s) in the assets registry."
        )

        response = QueryResponse(
            answer=answer_text,
            citations=[],
            highlights=highlights,
            flagged_claims=[],
            confidence=1.0,
            asset_tags=entities.asset_tags,
            intents=[i.value for i in entities.intents],
        )

        total_ms = int((time.perf_counter() - pipeline_start) * 1000)
        await _log_query(
            workspace_id=workspace_id,
            user_id=user_id,
            query=query,
            response=response,
            retrieval_ms=retrieval_ms,
            generation_ms=0,
            entities=entities,
        )
        logger.info(
            "NAVIGATION short-circuit in %d ms — %d highlights for %s",
            total_ms, len(highlights), entities.asset_tags,
        )
        return response

    # ── Step 5: Generate answer ──
    generation_start = time.perf_counter()
    raw_answer = await generator.generate_answer(query, context)
    generation_ms = int((time.perf_counter() - generation_start) * 1000)

    # ── Step 6: Verify citations ──
    verified = await verifier.verify_citations(raw_answer, all_chunks)

    # ── Step 7: Assemble response ──
    doc_urls = {}
    if graph_ctx.highlights:
        doc_ids = list({h.document_id for h in graph_ctx.highlights})
        sb = get_supabase()
        result = sb.table("documents").select("id, storage_path").in_("id", doc_ids).execute()
        for row in result.data:
            doc_urls[row["id"]] = row["storage_path"]

    highlights = [
        HighlightResponse(
            document_id=h.document_id,
            asset_tag=h.asset_tag,
            bbox_x=h.bbox_x,
            bbox_y=h.bbox_y,
            bbox_width=h.bbox_width,
            bbox_height=h.bbox_height,
            page_number=h.page_number,
            image_width=h.image_width,
            image_height=h.image_height,
            image_url=doc_urls.get(h.document_id),
        )
        for h in graph_ctx.highlights
    ]

    # ── Fallback: if no highlights but workspace has a P&ID, attach its image_url ──
    # This ensures the diagram viewer always shows the P&ID when one exists,
    # even if the queried asset wasn't found in assets_registry.
    pid_image_url = None
    if not highlights:
        sb = get_supabase()
        pid_doc = (
            sb.table("documents")
            .select("id, storage_path")
            .eq("workspace_id", workspace_id)
            .eq("document_type", "PID")
            .eq("processing_status", "completed")
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if pid_doc.data and pid_doc.data[0].get("storage_path"):
            pid_image_url = pid_doc.data[0]["storage_path"]

    citations = [
        CitationResponse(
            source_file=c.source_file,
            page_number=c.page_number,
            claim=c.claim,
        )
        for c in verified.verified_citations
    ]

    flagged = [
        FlaggedClaimResponse(
            claim=f.claim,
            cited_source=f.cited_source,
            cited_page=f.cited_page,
            reason=f.reason,
        )
        for f in verified.flagged_claims
    ]

    response = QueryResponse(
        answer=verified.answer_text,
        citations=citations,
        highlights=highlights,
        flagged_claims=flagged,
        confidence=verified.confidence_score,
        asset_tags=entities.asset_tags,
        intents=[i.value for i in entities.intents],
        pid_image_url=pid_image_url,
    )

    # ── Step 8: Log query ──
    total_ms = int((time.perf_counter() - pipeline_start) * 1000)
    await _log_query(
        workspace_id=workspace_id,
        user_id=user_id,
        query=query,
        response=response,
        retrieval_ms=retrieval_ms,
        generation_ms=generation_ms,
        entities=entities,
    )

    logger.info(
        "Query processed in %d ms (retrieval=%d ms, generation=%d ms) — "
        "%d citations, %d flagged, confidence=%.2f",
        total_ms, retrieval_ms, generation_ms,
        len(citations), len(flagged), verified.confidence_score,
    )

    return response


def _deduplicate_chunks(
    vector_chunks: list[VectorChunk],
    graph_pointed_chunks: list[VectorChunk],
) -> list[VectorChunk]:
    """Merge two chunk lists, deduplicating by chunk ID."""
    seen: set[str] = set()
    result: list[VectorChunk] = []
    for chunk in graph_pointed_chunks + vector_chunks:
        if chunk.id not in seen:
            result.append(chunk)
            seen.add(chunk.id)
    return result


async def _log_query(
    workspace_id: str,
    user_id: str | None,
    query: str,
    response: QueryResponse,
    retrieval_ms: int,
    generation_ms: int,
    entities: Any,
) -> None:
    """Insert a row into query_logs for observability."""
    try:
        sb = get_supabase()
        sb.table("query_logs").insert({
            "id": str(uuid.uuid4()),
            "workspace_id": workspace_id,
            "user_id": user_id,
            "query_text": query,
            "answer_text": response.answer,
            "citations": json.dumps([c.model_dump() for c in response.citations]),
            "flagged_claims": json.dumps([f.model_dump() for f in response.flagged_claims]),
            "asset_tag": entities.asset_tags[0] if entities.asset_tags else None,
            "asset_tags_referenced": entities.asset_tags,
            "intent": entities.intents[0].value if entities.intents else "general",
            "response_confidence": response.confidence,
            "retrieval_time_ms": retrieval_ms,
            "generation_time_ms": generation_ms,
        }).execute()
    except Exception as e:
        # Logging failures should never break the query response
        logger.warning("Failed to log query: %s", e)
