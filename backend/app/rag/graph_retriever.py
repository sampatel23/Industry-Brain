"""
Graph retriever — executes Cypher traversals against Neo4j
to fetch structured facts about assets.

This is Steps 3-4 + 6 of the query orchestration flow (PROJECT.md §7).
Coordinates are read directly from Postgres assets_registry — never LLM-generated.
"""

from __future__ import annotations

import logging

from app.db.supabase import get_supabase
from app.graph import neo4j_client
from app.models import (
    AssetInfo,
    FaultEvent,
    GraphContext,
    HighlightCoordinates,
    ProcedureInfo,
    RegulatoryRuleInfo,
)

logger = logging.getLogger(__name__)


async def retrieve_graph_context(
    workspace_id: str,
    asset_tags: list[str],
) -> GraphContext:
    """
    Traverse the knowledge graph for a list of asset tags.

    For each asset, fetches:
      - Fault events (HAD_FAULT)
      - Procedures (DOCUMENTED_IN)
      - Regulatory rules (GOVERNED_BY)
      - Bounding box coordinates (from Postgres, NOT the graph)

    Returns a consolidated GraphContext with all results merged
    and document_id/page_number pointers for chunk fetching.
    """
    ctx = GraphContext()

    for tag in asset_tags:
        # ── Coordinates from Postgres (deterministic, NOT LLM) ──
        highlights = await _fetch_asset_coordinates(workspace_id, tag)
        if highlights:
            ctx.highlights.extend(highlights)

        # ── Graph traversal (non-fatal if Neo4j Aura is idle/unreachable) ──
        records = []
        try:
            records = await neo4j_client.run_query(
                """
                MATCH (a:Asset {workspace_id: $workspace_id, tag: $tag})
                OPTIONAL MATCH (a)-[:HAD_FAULT]->(f:FaultEvent)
                OPTIONAL MATCH (a)-[:GOVERNED_BY]->(r:RegulatoryRule)
                OPTIONAL MATCH (a)-[:DOCUMENTED_IN]->(p:Procedure)
                RETURN a {.tag, .symbol_class, .workspace_id} AS asset,
                       collect(DISTINCT f {.*}) AS faults,
                       collect(DISTINCT r {.*}) AS rules,
                       collect(DISTINCT p {.*}) AS procedures
                """,
                {"workspace_id": workspace_id, "tag": tag},
            )
        except Exception as e:
            logger.warning("Neo4j query failed for asset %s (continuing with Postgres/vector): %s", tag, e)
            continue

        if not records:
            logger.info("No graph node found for asset %s in workspace %s", tag, workspace_id)
            continue

        record = records[0]
        asset_data = record.get("asset")
        if asset_data:
            ctx.assets.append(AssetInfo(
                tag=asset_data.get("tag", tag),
                symbol_class=asset_data.get("symbol_class"),
                workspace_id=workspace_id,
            ))

        # ── Fault events ──
        for f in record.get("faults", []):
            if not f:
                continue
            ctx.faults.append(FaultEvent(
                id=f.get("id", ""),
                event_date=str(f.get("event_date", "")) if f.get("event_date") else None,
                description=f.get("description"),
                resolution=f.get("resolution"),
                maintenance_log_id=f.get("maintenance_log_id"),
                document_id=f.get("document_id"),
                source_file=f.get("source_file"),
            ))

        # Collect raw procedure & rule dicts, resolving missing source_file from Postgres
        raw_procs = [p for p in record.get("procedures", []) if p]
        raw_rules = [r for r in record.get("rules", []) if r]
        missing_doc_ids = list({
            item["document_id"]
            for item in raw_procs + raw_rules
            if item.get("document_id") and not item.get("source_file")
        })
        doc_name_map: dict[str, str] = {}
        if missing_doc_ids:
            sb = get_supabase()
            doc_rows = sb.table("documents").select("id, file_name").in_("id", missing_doc_ids).execute()
            for row in (doc_rows.data or []):
                if row.get("file_name"):
                    doc_name_map[row["id"]] = row["file_name"]

        # ── Procedures ──
        for p in raw_procs:
            doc_id = p.get("document_id")
            src_file = p.get("source_file") or (doc_name_map.get(doc_id) if doc_id else None)
            ctx.procedures.append(ProcedureInfo(
                id=p.get("id", ""),
                summary=p.get("summary"),
                document_id=doc_id,
                page_number=p.get("page_number"),
                source_file=src_file,
            ))
            # Collect pointers for chunk fetching
            if doc_id:
                ctx.pointed_references.append({
                    "document_id": doc_id,
                    "page_number": p.get("page_number"),
                    "type": "procedure",
                })

        # ── Regulatory rules ──
        for r in raw_rules:
            doc_id = r.get("document_id")
            src_file = r.get("source_file") or (doc_name_map.get(doc_id) if doc_id else None)
            ctx.rules.append(RegulatoryRuleInfo(
                id=r.get("id", ""),
                clause_ref=r.get("clause_ref"),
                summary=r.get("summary"),
                document_id=doc_id,
                page_number=r.get("page_number"),
                source_file=src_file,
            ))
            if doc_id:
                ctx.pointed_references.append({
                    "document_id": doc_id,
                    "page_number": r.get("page_number"),
                    "type": "regulatory_rule",
                })



    logger.info(
        "Graph context for %s: %d assets, %d faults, %d procedures, %d rules, %d highlights",
        asset_tags, len(ctx.assets), len(ctx.faults),
        len(ctx.procedures), len(ctx.rules), len(ctx.highlights),
    )
    return ctx


async def _fetch_asset_coordinates(
    workspace_id: str,
    asset_tag: str,
) -> list[HighlightCoordinates]:
    """
    Fetch all matching bounding box coordinates from assets_registry (Postgres)
    across all P&ID drawings and pages for the workspace.

    These come directly from CV symbol detection + tag association — never LLM-generated.
    """
    sb = get_supabase()
    ext_cols = (
        "document_id, asset_tag, symbol_class, bbox_x, bbox_y, bbox_width, bbox_height, "
        "page_number, image_width, image_height, confidence, detector_model, "
        "association_score, page_image_url"
    )
    base_cols = (
        "document_id, asset_tag, symbol_class, bbox_x, bbox_y, bbox_width, bbox_height, "
        "page_number, image_width, image_height, confidence"
    )

    try:
        result = (
            sb.table("assets_registry")
            .select(ext_cols)
            .eq("workspace_id", workspace_id)
            .eq("asset_tag", asset_tag)
            .order("page_number", desc=False)
            .execute()
        )
    except Exception as e:
        if any(c in str(e) for c in ("PGRST204", "42703", "does not exist", "Could not find")):
            result = (
                sb.table("assets_registry")
                .select(base_cols)
                .eq("workspace_id", workspace_id)
                .eq("asset_tag", asset_tag)
                .order("page_number", desc=False)
                .execute()
            )
        else:
            raise

    if not result.data:
        return []

    highlights: list[HighlightCoordinates] = []
    for row in result.data:
        highlights.append(HighlightCoordinates(
            document_id=row["document_id"],
            asset_tag=row["asset_tag"],
            bbox_x=float(row.get("bbox_x") or 0),
            bbox_y=float(row.get("bbox_y") or 0),
            bbox_width=float(row.get("bbox_width") or 0),
            bbox_height=float(row.get("bbox_height") or 0),
            page_number=row.get("page_number"),
            image_width=row.get("image_width"),
            image_height=row.get("image_height"),
            symbol_class=row.get("symbol_class"),
            confidence=float(row["confidence"]) if row.get("confidence") is not None else None,
            detector_model=row.get("detector_model"),
            association_score=(
                float(row["association_score"])
                if row.get("association_score") is not None
                else None
            ),
            page_image_url=row.get("page_image_url"),
        ))

    return highlights
