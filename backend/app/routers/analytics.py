"""
Analytics API endpoints — workspace intelligence dashboard.

  GET /analytics/{workspace_id}/summary — aggregated stats
  GET /analytics/{workspace_id}/recent  — recent query activity
"""

from __future__ import annotations

import logging

from fastapi import APIRouter

from app.db.supabase import get_supabase

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/{workspace_id}/summary")
async def get_analytics_summary(workspace_id: str):
    """
    Aggregated workspace stats from query_logs and documents.

    Returns total queries, average confidence, average response time,
    document type breakdown, and top queried assets.
    """
    sb = get_supabase()

    # ── Query stats ──
    logs = (
        sb.table("query_logs")
        .select("response_confidence, retrieval_time_ms, generation_time_ms, intent, asset_tag, created_at")
        .eq("workspace_id", workspace_id)
        .order("created_at", desc=True)
        .limit(500)
        .execute()
    )
    query_data = logs.data or []
    total_queries = len(query_data)

    avg_confidence = 0
    avg_retrieval_ms = 0
    avg_generation_ms = 0
    intent_counts = {}
    asset_counts = {}

    if total_queries > 0:
        confidences = [q["response_confidence"] for q in query_data if q.get("response_confidence") is not None]
        retrieval_times = [q["retrieval_time_ms"] for q in query_data if q.get("retrieval_time_ms") is not None]
        generation_times = [q["generation_time_ms"] for q in query_data if q.get("generation_time_ms") is not None]

        avg_confidence = round(sum(confidences) / len(confidences), 2) if confidences else 0
        avg_retrieval_ms = round(sum(retrieval_times) / len(retrieval_times)) if retrieval_times else 0
        avg_generation_ms = round(sum(generation_times) / len(generation_times)) if generation_times else 0

        for q in query_data:
            intent = q.get("intent", "general")
            intent_counts[intent] = intent_counts.get(intent, 0) + 1
            tag = q.get("asset_tag")
            if tag:
                asset_counts[tag] = asset_counts.get(tag, 0) + 1

    # ── Document stats (workspace + shared global regulatory acts) ──
    ws_docs = (
        sb.table("documents")
        .select("id, document_type")
        .eq("workspace_id", workspace_id)
        .execute()
    ).data or []
    global_docs = (
        sb.table("documents")
        .select("id, document_type")
        .eq("document_type", "FACTORIES_ACT")
        .eq("processing_status", "completed")
        .execute()
    ).data or []

    doc_types = {}
    seen_doc_ids = set()
    for d in ws_docs + global_docs:
        if d["id"] in seen_doc_ids:
            continue
        seen_doc_ids.add(d["id"])
        dt = d.get("document_type", "Unknown")
        doc_types[dt] = doc_types.get(dt, 0) + 1

    # ── Asset count ──
    assets = (
        sb.table("assets_registry")
        .select("id")
        .eq("workspace_id", workspace_id)
        .execute()
    )
    total_assets = len(assets.data or [])

    # ── Top queried assets ──
    top_assets = sorted(asset_counts.items(), key=lambda x: x[1], reverse=True)[:10]

    return {
        "total_queries": total_queries,
        "avg_confidence": avg_confidence,
        "avg_retrieval_ms": avg_retrieval_ms,
        "avg_generation_ms": avg_generation_ms,
        "avg_total_ms": avg_retrieval_ms + avg_generation_ms,
        "total_documents": sum(doc_types.values()),
        "total_assets": total_assets,
        "document_types": doc_types,
        "intent_breakdown": intent_counts,
        "top_assets": [{"tag": tag, "queries": count} for tag, count in top_assets],
    }


@router.get("/{workspace_id}/recent")
async def get_recent_queries(workspace_id: str):
    """Last 20 queries with full metadata for the activity feed."""
    sb = get_supabase()
    result = (
        sb.table("query_logs")
        .select("query_text, answer_text, response_confidence, retrieval_time_ms, generation_time_ms, intent, asset_tag, created_at")
        .eq("workspace_id", workspace_id)
        .order("created_at", desc=True)
        .limit(20)
        .execute()
    )
    return {"queries": result.data or []}
