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

    graph_ctx, vector_result = await asyncio.gather(
        graph_task, vector_task, return_exceptions=True
    )
    if isinstance(graph_ctx, Exception):
        logger.warning("Graph retrieval failed: %s", graph_ctx)
        from app.models import GraphContext
        graph_ctx = GraphContext()

    if isinstance(vector_result, Exception):
        if Intent.NAVIGATION in entities.intents and graph_ctx.highlights and entities.asset_tags:
            logger.warning("Vector retrieval failed during navigation query (continuing with highlights): %s", vector_result)
            vector_chunks = []
        else:
            raise vector_result
    else:
        vector_chunks = vector_result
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
            document_type="MAINTENANCE",
            source_file=fault.source_file or "maintenance_logs.csv",
            similarity=1.0,
        ))

    context = context_builder.build_context(graph_ctx, vector_chunks, graph_pointed_chunks)

    # ── Step 4.5: Short-circuit for pure NAVIGATION with known coordinates ──
    # Only short-circuit when the user is solely asking to locate an asset;
    # combined queries (e.g. locate + fault history/maintenance) continue to RAG.
    if (
        entities.intents == [Intent.NAVIGATION]
        and graph_ctx.highlights
        and entities.asset_tags
    ):
        highlights = _build_highlight_responses(graph_ctx.highlights)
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

    # ── Step 5: Generate answer (or refuse cleanly if no document context exists) ──
    has_document_context = bool(
        all_chunks
        or graph_ctx.faults
        or graph_ctx.procedures
        or graph_ctx.rules
    )

    if not has_document_context:
        highlights = _build_highlight_responses(graph_ctx.highlights)
        pid_image_url = None if highlights else _fetch_fallback_pid_url(workspace_id)

        answer_text = "This detail is not available in the uploaded files."
        if highlights:
            tags_str = ", ".join(dict.fromkeys(h.asset_tag for h in highlights if h.asset_tag))
            answer_text += (
                f"\n\n*(However, **{tags_str}** was detected on your uploaded P&ID diagram and highlighted in the viewer.)*"
            )

        response = QueryResponse(
            answer=answer_text,
            citations=[],
            highlights=highlights,
            flagged_claims=[],
            confidence=0.0,
            asset_tags=entities.asset_tags,
            intents=[i.value for i in entities.intents],
            pid_image_url=pid_image_url,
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
        logger.info("No uploaded-file context matched in %d ms for query=%r", total_ms, query[:80])
        return response

    generation_start = time.perf_counter()
    raw_answer = await generator.generate_answer(query, context)
    generation_ms = int((time.perf_counter() - generation_start) * 1000)

    # ── Step 6: Verify citations ──
    verified = await verifier.verify_citations(raw_answer, all_chunks)

    # ── Step 7: Assemble response ──
    highlights = _build_highlight_responses(graph_ctx.highlights)

    # ── Fallback: if no highlights but workspace has a P&ID, attach its image_url ──
    # This ensures the diagram viewer always shows the P&ID when one exists,
    # even if the queried asset wasn't found in assets_registry.
    pid_image_url = None if highlights else _fetch_fallback_pid_url(workspace_id)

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


def _fetch_fallback_pid_url(workspace_id: str) -> str | None:
    """Return page 1 image URL of the workspace's latest completed P&ID, if any."""
    sb = get_supabase()
    pid_doc = (
        sb.table("documents")
        .select("id, storage_path, metadata")
        .eq("workspace_id", workspace_id)
        .eq("document_type", "PID")
        .eq("processing_status", "completed")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if pid_doc.data:
        row = pid_doc.data[0]
        meta = _parse_metadata(row.get("metadata"))
        page_images = meta.get("page_images") or {}
        return page_images.get("1") or row.get("storage_path")
    return None


def _parse_metadata(raw_meta: Any) -> dict[str, Any]:
    """Safely normalize documents.metadata (dict or JSON string) into a dict."""
    if isinstance(raw_meta, dict):
        return raw_meta
    if isinstance(raw_meta, str):
        try:
            parsed = json.loads(raw_meta)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _build_highlight_responses(highlights: list[Any]) -> list[HighlightResponse]:
    """Resolve page-aware P&ID image URLs and build HighlightResponse objects."""
    if not highlights:
        return []

    doc_urls: dict[str, str] = {}
    page_urls: dict[tuple[str, int], str] = {}
    missing_url_doc_ids = list({
        h.document_id for h in highlights if not getattr(h, "page_image_url", None)
    })

    if missing_url_doc_ids:
        sb = get_supabase()
        result = (
            sb.table("documents")
            .select("id, storage_path, metadata")
            .in_("id", missing_url_doc_ids)
            .execute()
        )
        for row in (result.data or []):
            doc_id = row["id"]
            if row.get("storage_path"):
                doc_urls[doc_id] = row["storage_path"]
            meta = _parse_metadata(row.get("metadata"))
            for page_key, url in (meta.get("page_images") or {}).items():
                try:
                    page_urls[(doc_id, int(page_key))] = url
                except (ValueError, TypeError):
                    continue

    responses: list[HighlightResponse] = []
    for h in highlights:
        page_num = h.page_number or 1
        image_url = (
            getattr(h, "page_image_url", None)
            or page_urls.get((h.document_id, page_num))
            or doc_urls.get(h.document_id)
        )
        responses.append(HighlightResponse(
            document_id=h.document_id,
            asset_tag=h.asset_tag,
            bbox_x=h.bbox_x,
            bbox_y=h.bbox_y,
            bbox_width=h.bbox_width,
            bbox_height=h.bbox_height,
            page_number=h.page_number,
            image_width=h.image_width,
            image_height=h.image_height,
            image_url=image_url,
            symbol_class=getattr(h, "symbol_class", None),
            confidence=getattr(h, "confidence", None),
            detector_model=getattr(h, "detector_model", None),
            association_score=getattr(h, "association_score", None),
        ))
    return responses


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
