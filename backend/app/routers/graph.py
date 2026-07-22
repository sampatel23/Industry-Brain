"""
Knowledge Graph API endpoint — visual graph explorer.

  GET /graph/{workspace_id}/nodes — returns a node/edge graph of assets
"""

from __future__ import annotations

import logging

from fastapi import APIRouter

from app.db.supabase import get_supabase
from app.graph.neo4j_client import get_driver

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/{workspace_id}/nodes")
async def get_graph_nodes(workspace_id: str):
    """
    Build a visual graph from the assets_registry and Neo4j relationships.

    Returns nodes (assets) and edges (relationships) for the frontend
    force-directed graph visualization.
    """
    sb = get_supabase()

    # ── Get all assets from Supabase ──
    assets_result = (
        sb.table("assets_registry")
        .select("asset_tag, symbol_class, confidence, document_id")
        .eq("workspace_id", workspace_id)
        .execute()
    )
    assets = assets_result.data or []

    # Build unique nodes
    node_map = {}
    for a in assets:
        tag = a["asset_tag"]
        if tag not in node_map:
            node_map[tag] = {
                "id": tag,
                "label": tag,
                "type": a.get("symbol_class", "unknown"),
                "confidence": a.get("confidence", 0),
                "document_id": a.get("document_id"),
            }

    nodes = list(node_map.values())

    # ── Get edges from Neo4j ──
    edges = []
    try:
        driver = get_driver()
        async with driver.session() as session:
            result = await session.run(
                """
                MATCH (a:Asset {workspace_id: $ws})-[r]->(b)
                RETURN a.tag AS source, type(r) AS rel, b.tag AS target
                LIMIT 500
                """,
                ws=workspace_id,
            )
            records = await result.data()
            for rec in records:
                if rec.get("source") and rec.get("target"):
                    edges.append({
                        "source": rec["source"],
                        "target": rec["target"],
                        "type": rec.get("rel", "RELATED_TO"),
                    })
    except Exception as e:
        logger.warning("Neo4j graph query failed (graph may be empty): %s", e)

    # ── Also create edges for assets sharing the same document ──
    doc_assets = {}
    for a in assets:
        doc_id = a.get("document_id")
        tag = a["asset_tag"]
        if doc_id:
            doc_assets.setdefault(doc_id, []).append(tag)

    # Create LOCATED_ON edges for assets on the same P&ID
    edge_set = {(e["source"], e["target"]) for e in edges}
    for doc_id, tags in doc_assets.items():
        for i in range(len(tags)):
            for j in range(i + 1, min(i + 5, len(tags))):  # Limit density
                pair = (tags[i], tags[j])
                if pair not in edge_set and (pair[1], pair[0]) not in edge_set:
                    edges.append({
                        "source": tags[i],
                        "target": tags[j],
                        "type": "SAME_PID",
                    })
                    edge_set.add(pair)

    # ── Get documents for context ──
    docs_result = (
        sb.table("documents")
        .select("id, file_name, document_type")
        .eq("workspace_id", workspace_id)
        .execute()
    )
    doc_names = {d["id"]: d for d in (docs_result.data or [])}

    return {
        "nodes": nodes,
        "edges": edges,
        "documents": doc_names,
        "total_nodes": len(nodes),
        "total_edges": len(edges),
    }
