"""
Vector retriever — semantic similarity search against pgvector
via Supabase's match_document_chunks RPC.

This is Step 5 of the query orchestration flow (PROJECT.md §7).
Implements safety-document boosting from §8.
"""

from __future__ import annotations

import logging

from app.config import get_settings
from app.db.supabase import get_supabase
from app.models import Intent, VectorChunk
from app.services import llm

logger = logging.getLogger(__name__)


async def retrieve_vector_context(
    workspace_id: str,
    query: str,
    intents: list[Intent],
    has_safety_keywords: bool,
) -> list[VectorChunk]:
    """
    Retrieve relevant document chunks via semantic similarity.

    1. Embed the query.
    2. Call match_document_chunks RPC (filtered by workspace, similarity floor).
    3. If safety keywords detected, make a second call filtered to
       FACTORIES_ACT documents and merge results — ensures regulatory
       context appears even when phrasing doesn't match semantically.

    Returns deduplicated, sorted chunks.
    """
    settings = get_settings()
    sb = get_supabase()

    # 1. Embed the query
    embed_result = await llm.embed_texts([query])
    query_embedding: list[float] = embed_result.data[0]

    # 2. Primary vector search (over-fetch slightly, then diversify across documents)
    primary_results = _call_match_rpc(
        sb,
        query_embedding=query_embedding,
        workspace_id=workspace_id,
        match_count=settings.VECTOR_MATCH_COUNT * 2,
        similarity_floor=settings.SIMILARITY_FLOOR,
    )

    raw_chunks = _parse_rpc_results(primary_results)
    chunks = _diversify_and_dedup_chunks(
        raw_chunks,
        limit=settings.VECTOR_MATCH_COUNT,
        max_per_document=max(3, settings.VECTOR_MATCH_COUNT // 2),
    )
    seen_ids = {c.id for c in chunks}
    seen_texts = {_normalize_chunk_text(c.chunk_text) for c in chunks}

    # 3. Safety-document boosting (includes global FACTORIES_ACT across all workspaces)
    if has_safety_keywords or any(
        i in (Intent.FAULT_DIAGNOSIS, Intent.MAINTENANCE, Intent.REGULATION) for i in intents
    ):
        safety_results = _call_match_rpc(
            sb,
            query_embedding=query_embedding,
            workspace_id=workspace_id,
            match_count=settings.SAFETY_BOOST_MATCH_COUNT,
            similarity_floor=settings.SIMILARITY_FLOOR * 0.85,  # Lower floor for safety docs
            filter_document_type="FACTORIES_ACT",
            include_global=True,
        )
        # Pre-migration fallback: if migration_global_regulatory.sql hasn't added
        # is_global/include_global yet, search any FACTORIES_ACT document's workspace.
        if not safety_results:
            global_docs = (
                sb.table("documents")
                .select("workspace_id")
                .eq("document_type", "FACTORIES_ACT")
                .eq("processing_status", "completed")
                .execute()
            )
            seen_ws = {workspace_id}
            for gd in (global_docs.data or []):
                gws = gd.get("workspace_id")
                if gws and gws not in seen_ws:
                    seen_ws.add(gws)
                    safety_results.extend(_call_match_rpc(
                        sb,
                        query_embedding=query_embedding,
                        workspace_id=gws,
                        match_count=settings.SAFETY_BOOST_MATCH_COUNT,
                        similarity_floor=settings.SIMILARITY_FLOOR * 0.85,
                        filter_document_type="FACTORIES_ACT",
                        include_global=True,
                    ))

        for chunk in _parse_rpc_results(safety_results):
            norm_text = _normalize_chunk_text(chunk.chunk_text)
            if chunk.id not in seen_ids and norm_text not in seen_texts:
                chunks.append(chunk)
                seen_ids.add(chunk.id)
                seen_texts.add(norm_text)

    # Sort by similarity descending
    chunks.sort(key=lambda c: c.similarity, reverse=True)

    logger.info(
        "Vector retrieval: %d chunks (safety_boost=%s, query=%r)",
        len(chunks), has_safety_keywords, query[:80],
    )
    return chunks


def _normalize_chunk_text(text: str) -> str:
    """Normalize whitespace for duplicate-chunk text detection."""
    return " ".join((text or "").split()).lower()


def _diversify_and_dedup_chunks(
    chunks: list[VectorChunk],
    *,
    limit: int,
    max_per_document: int,
) -> list[VectorChunk]:
    """
    Remove duplicate chunk texts and prevent any single document from filling
    every top-k slot when other documents also matched above similarity_floor.
    """
    deduped: list[VectorChunk] = []
    seen_texts: set[str] = set()
    for chunk in sorted(chunks, key=lambda c: c.similarity, reverse=True):
        norm = _normalize_chunk_text(chunk.chunk_text)
        if norm in seen_texts:
            continue
        seen_texts.add(norm)
        deduped.append(chunk)

    selected: list[VectorChunk] = []
    overflow: list[VectorChunk] = []
    doc_counts: dict[str, int] = {}

    for chunk in deduped:
        doc_key = chunk.document_id or (chunk.source_file or "")
        count = doc_counts.get(doc_key, 0)
        if count < max_per_document:
            selected.append(chunk)
            doc_counts[doc_key] = count + 1
            if len(selected) >= limit:
                return selected
        else:
            overflow.append(chunk)

    # Backfill remaining slots only if fewer than `limit` unique-doc chunks exist
    for chunk in overflow:
        if len(selected) >= limit:
            break
        selected.append(chunk)

    return selected


def _call_match_rpc(
    sb,
    *,
    query_embedding: list[float],
    workspace_id: str,
    match_count: int,
    similarity_floor: float,
    filter_document_type: str | None = None,
    include_global: bool = True,
) -> list[dict]:
    """Call the match_document_chunks Supabase RPC function."""
    params = {
        "query_embedding": query_embedding,
        "match_workspace_id": workspace_id,
        "match_count": match_count,
        "similarity_floor": similarity_floor,
        "include_global": include_global,
    }
    if filter_document_type:
        params["filter_document_type"] = filter_document_type

    try:
        result = sb.rpc("match_document_chunks", params).execute()
        return result.data or []
    except Exception as e:
        # Backwards compatibility if migration_global_regulatory.sql hasn't updated RPC signature yet
        if "include_global" in str(e) or "PGRST202" in str(e):
            params.pop("include_global", None)
            result = sb.rpc("match_document_chunks", params).execute()
            return result.data or []
        raise


def _parse_rpc_results(rows: list[dict]) -> list[VectorChunk]:
    """Convert raw RPC results into VectorChunk objects."""
    return [
        VectorChunk(
            id=row["id"],
            document_id=row["document_id"],
            chunk_text=row["chunk_text"],
            page_number=row.get("page_number"),
            document_type=row.get("document_type"),
            source_file=row.get("source_file"),
            similarity=float(row.get("similarity", 0)),
        )
        for row in rows
    ]


async def fetch_chunks_by_reference(
    workspace_id: str,
    references: list[dict],
) -> list[VectorChunk]:
    """
    Fetch specific chunks by document_id + page_number pointers.

    Used to hydrate graph-pointed references — the graph stores
    pointers (document_id, page_number) not text; this fetches
    the actual chunk text from Postgres.
    """
    if not references:
        return []

    sb = get_supabase()
    chunks: list[VectorChunk] = []
    seen: set[str] = set()

    for ref in references:
        doc_id = ref.get("document_id")
        page = ref.get("page_number")
        if not doc_id:
            continue

        query = (
            sb.table("document_chunks")
            .select("id, document_id, chunk_text, page_number, document_type, source_file")
            .eq("workspace_id", workspace_id)
            .eq("document_id", doc_id)
        )
        if page is not None:
            query = query.eq("page_number", page)

        result = query.limit(3).execute()

        for row in result.data or []:
            if row["id"] not in seen:
                chunks.append(VectorChunk(
                    id=row["id"],
                    document_id=row["document_id"],
                    chunk_text=row["chunk_text"],
                    page_number=row.get("page_number"),
                    document_type=row.get("document_type"),
                    source_file=row.get("source_file"),
                    similarity=1.0,  # Direct reference — highest relevance
                ))
                seen.add(row["id"])

    return chunks
