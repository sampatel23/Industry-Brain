"""
Ingestion service — orchestrates document processing into the
vector store (Supabase/pgvector) and knowledge graph (Neo4j).

Three public entry points:
  ingest_pdf()   — PDF → chunks → embeddings → document_chunks
  ingest_csv()   — CSV → maintenance_logs
  sync_to_graph() — Postgres data → Neo4j nodes + relationships
"""

from __future__ import annotations

import csv
import io
import json
import logging
import tempfile
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF

from app.config import get_settings
from app.cv.pipeline import (
    get_existing_completed_pid,
    persist_pid_detections,
    run_pid_cv_on_image,
    upload_to_storage,
)
from app.db.supabase import get_supabase
from app.graph import neo4j_client
from app.models import Chunk, DocumentType
from app.services import llm
from app.services.chunker import chunk_pdf
from app.rag.prompts import GRAPH_EXTRACTION_PROMPT

logger = logging.getLogger(__name__)


# ── PDF Ingestion ────────────────────────────────────────────────

async def ingest_pdf(
    workspace_id: str,
    file_name: str,
    file_bytes: bytes,
    document_type: DocumentType,
) -> dict[str, Any]:
    """
    Full PDF ingestion pipeline:
    1. Register document in `documents` table
    2. Chunk the PDF (paragraph-aware)
    3. Embed all chunks
    4. Bulk-insert into `document_chunks`
    5. Mark document as complete
    """
    sb = get_supabase()

    if document_type == DocumentType.PID:
        existing_pid = get_existing_completed_pid(sb, workspace_id)
        if existing_pid:
            from fastapi import HTTPException
            raise HTTPException(
                status_code=409,
                detail=(
                    "This workspace already has a P&ID diagram uploaded "
                    f"({existing_pid.get('file_name') or 'existing P&ID'}). "
                    "Only 1 P&ID per workspace is allowed right now — switch to or create a new workspace to upload another."
                ),
            )

    # 1. Register document
    doc_id = str(uuid.uuid4())
    sb.table("documents").insert({
        "id": doc_id,
        "workspace_id": workspace_id,
        "file_name": file_name,
        "document_type": document_type.value,
        "storage_path": f"documents/{workspace_id}/{file_name}",
        "processing_status": "processing",
    }).execute()

    logger.info("Registered document %s (%s) for workspace %s", doc_id, file_name, workspace_id)

    if document_type == DocumentType.PID:
        return await _ingest_pid_pdf(
            workspace_id=workspace_id,
            doc_id=doc_id,
            file_name=file_name,
            file_bytes=file_bytes,
        )

    try:
        # 2. Chunk
        chunks = chunk_pdf(file_bytes, file_name)
        logger.info("Chunked %s into %d chunks", file_name, len(chunks))

        if not chunks:
            _mark_document_complete(doc_id, error="No text extracted from PDF")
            return {"document_id": doc_id, "chunks": 0, "status": "failed"}

        # 3. Embed
        texts = [c.text for c in chunks]
        embed_result = await llm.embed_texts(texts)
        embeddings: list[list[float]] = embed_result.data

        # 4. Bulk insert chunks
        rows = [
            {
                "id": str(uuid.uuid4()),
                "workspace_id": workspace_id,
                "document_id": doc_id,
                "chunk_text": chunk.text,
                "embedding": embedding,
                "page_number": chunk.page_number,
                "document_type": document_type.value,
                "source_file": chunk.source_file,
                "chunk_index": chunk.chunk_index,
            }
            for chunk, embedding in zip(chunks, embeddings)
        ]

        # Supabase batch insert (insert in batches of 100 to avoid payload limits)
        for i in range(0, len(rows), 100):
            sb.table("document_chunks").insert(rows[i : i + 100]).execute()

        # 5. Mark complete
        _mark_document_complete(doc_id)
        logger.info("Ingested %s: %d chunks, embeddings in %d ms", file_name, len(chunks), embed_result.elapsed_ms)

        return {
            "document_id": doc_id,
            "chunks": len(chunks),
            "embedding_time_ms": embed_result.elapsed_ms,
            "status": "completed",
        }

    except Exception:
        _mark_document_complete(doc_id, error="Ingestion failed")
        raise


def _process_pid_page(
    workspace_id: str,
    doc_id: str,
    page_number: int,
    image_bytes: bytes,
) -> dict[str, Any]:
    """Run the P&ID CV pipeline on one rendered PDF page and persist results."""
    sb = get_supabase()
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
            tmp.write(image_bytes)
            tmp_path = tmp.name

        cv_result = run_pid_cv_on_image(tmp_path)
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)

    page_image_url = upload_to_storage(
        sb,
        bucket_path=f"pids/{doc_id}/page_{page_number}.png",
        file_bytes=image_bytes,
        content_type="image/png",
    )

    counts = persist_pid_detections(
        sb,
        workspace_id=workspace_id,
        document_id=doc_id,
        page_number=page_number,
        page_image_url=page_image_url,
        detections=cv_result.detections,
    )

    return {
        "page_number": page_number,
        "page_image_url": page_image_url,
        "detections": len(cv_result.detections),
        "matched": cv_result.matched_count,
        "ambiguous": cv_result.ambiguous_count,
        "unmatched": cv_result.unmatched_count,
        "detector_model": cv_result.detector_model,
        **counts,
    }


async def _ingest_pid_pdf(
    workspace_id: str,
    doc_id: str,
    file_name: str,
    file_bytes: bytes,
) -> dict[str, Any]:
    """
    Ingest a P&ID PDF:
      1. Upload original PDF to Supabase Storage
      2. Render one page at a time via PyMuPDF (capped to avoid OOM on huge CAD sheets)
      3. Run symbol detection + EasyOCR detect + PaddleOCR rec + association per page
      4. Persist all detections to pid_detections and matched assets to assets_registry
      5. Mark document complete with cv_completed=True
    """
    sb = get_supabase()
    settings = get_settings()

    pdf_url = upload_to_storage(
        sb,
        bucket_path=f"pids/{doc_id}/source_{file_name}",
        file_bytes=file_bytes,
        content_type="application/pdf",
    )

    doc = None
    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        total_pages = len(doc)
        if total_pages == 0:
            _mark_document_complete(doc_id, error="P&ID PDF contains 0 pages", is_pid=True)
            return {"document_id": doc_id, "pages": 0, "status": "failed"}

        page_images: dict[str, str] = {}
        page_summaries: list[dict[str, Any]] = []
        total_detections = 0
        total_matched = 0
        total_ambiguous = 0
        total_unmatched = 0

        for page_idx in range(total_pages):
            page = doc[page_idx]
            page_num = page_idx + 1

            # Render at target DPI, capping maximum side length at 3600px
            zoom = settings.PID_PDF_RENDER_DPI / 72.0
            rect = page.rect
            max_side = max(rect.width, rect.height) * zoom
            if max_side > 3600:
                zoom *= 3600.0 / max_side
            matrix = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            image_bytes = pix.tobytes("png")
            del pix  # Release pixel buffer promptly before next page

            page_res = _process_pid_page(
                workspace_id=workspace_id,
                doc_id=doc_id,
                page_number=page_num,
                image_bytes=image_bytes,
            )
            if page_res.get("page_image_url"):
                page_images[str(page_num)] = page_res["page_image_url"]

            total_detections += page_res["detections"]
            total_matched += page_res["matched"]
            total_ambiguous += page_res["ambiguous"]
            total_unmatched += page_res["unmatched"]
            page_summaries.append(page_res)

        primary_image_url = page_images.get("1") or pdf_url or f"documents/{workspace_id}/{file_name}"
        sb.table("documents").update({
            "storage_path": primary_image_url,
            "page_count": total_pages,
            "processing_status": "completed",
            "cv_completed": True,
            "metadata": {
                "pdf_storage_path": pdf_url,
                "page_images": page_images,
                "detector_model": page_summaries[0]["detector_model"] if page_summaries else settings.PID_DETECTOR,
            },
        }).eq("id", doc_id).execute()

        logger.info(
            "Ingested P&ID PDF %s (%d pages): %d detections (%d matched, %d ambiguous, %d unmatched)",
            file_name, total_pages, total_detections, total_matched, total_ambiguous, total_unmatched,
        )

        return {
            "document_id": doc_id,
            "document_type": "PID",
            "pages": total_pages,
            "detections": total_detections,
            "matched": total_matched,
            "ambiguous": total_ambiguous,
            "unmatched": total_unmatched,
            "page_results": page_summaries,
            "status": "completed",
        }
    except Exception:
        _mark_document_complete(doc_id, error="P&ID PDF CV ingestion failed", is_pid=True)
        raise
    finally:
        if doc is not None:
            doc.close()


def _mark_document_complete(
    doc_id: str,
    *,
    error: str | None = None,
    is_pid: bool = False,
) -> None:
    sb = get_supabase()
    update: dict[str, Any] = {
        "processing_status": "failed" if error else "completed",
    }
    if is_pid:
        update["cv_completed"] = error is None
    else:
        update["embedding_completed"] = error is None
    if error:
        update["metadata"] = {"error": error}
    sb.table("documents").update(update).eq("id", doc_id).execute()


# ── CSV Ingestion (Maintenance Logs) ─────────────────────────────

async def ingest_csv(
    workspace_id: str,
    file_name: str,
    file_bytes: bytes,
) -> dict[str, Any]:
    """
    Parse a maintenance CSV and insert rows into maintenance_logs.

    Expected columns (flexible matching):
      asset_tag | event_date | description | resolution
    """
    sb = get_supabase()

    # Register document
    doc_id = str(uuid.uuid4())
    sb.table("documents").insert({
        "id": doc_id,
        "workspace_id": workspace_id,
        "file_name": file_name,
        "document_type": "MAINTENANCE",
        "storage_path": f"documents/{workspace_id}/{file_name}",
        "processing_status": "processing",
    }).execute()

    try:
        text = file_bytes.decode("utf-8-sig")  # Handle BOM
        reader = csv.DictReader(io.StringIO(text))

        # Flexible column name matching
        col_map = _map_csv_columns(reader.fieldnames or [])
        rows: list[dict[str, Any]] = []

        for raw_row in reader:
            asset_tag = raw_row.get(col_map.get("asset_tag", ""), "").strip()
            if not asset_tag:
                continue  # Skip rows without an asset tag

            event_date = _parse_date(raw_row.get(col_map.get("event_date", ""), ""))

            rows.append({
                "id": str(uuid.uuid4()),
                "workspace_id": workspace_id,
                "document_id": doc_id,
                "asset_tag": asset_tag,
                "event_date": event_date,
                "description": raw_row.get(col_map.get("description", ""), "").strip() or None,
                "resolution": raw_row.get(col_map.get("resolution", ""), "").strip() or None,
                "raw_row": json.dumps(dict(raw_row)),
            })

        # Bulk insert
        for i in range(0, len(rows), 100):
            sb.table("maintenance_logs").insert(rows[i : i + 100]).execute()

        _mark_document_complete(doc_id)
        logger.info("Ingested CSV %s: %d maintenance log rows", file_name, len(rows))

        return {"document_id": doc_id, "rows": len(rows), "status": "completed"}

    except Exception:
        _mark_document_complete(doc_id, error="CSV ingestion failed")
        raise


def _map_csv_columns(fieldnames: list[str]) -> dict[str, str]:
    """
    Map expected logical columns to actual CSV column names.
    Handles variations like 'Asset Tag', 'asset_tag', 'Equipment ID', etc.
    """
    mapping: dict[str, str] = {}
    lower_fields = {f.lower().strip(): f for f in fieldnames}

    asset_candidates = ["asset_tag", "asset tag", "equipment id", "equipment_id", "tag", "asset"]
    date_candidates = ["event_date", "event date", "date", "failure_date", "failure date"]
    desc_candidates = ["description", "fault_description", "fault description", "issue", "problem"]
    res_candidates = ["resolution", "fix", "action_taken", "action taken", "corrective_action"]

    for key, candidates in [
        ("asset_tag", asset_candidates),
        ("event_date", date_candidates),
        ("description", desc_candidates),
        ("resolution", res_candidates),
    ]:
        for c in candidates:
            if c in lower_fields:
                mapping[key] = lower_fields[c]
                break

    return mapping


def _parse_date(value: str) -> str | None:
    """Try common date formats. Return ISO string or None."""
    value = value.strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return None


# ── Neo4j Graph Sync ─────────────────────────────────────────────

async def sync_to_graph(workspace_id: str) -> dict[str, Any]:
    """
    Sync Postgres data into Neo4j for a workspace.

    Three phases:
    1. Assets (from assets_registry)
    2. Fault events (from maintenance_logs)
    3. Procedures + Regulatory rules (LLM-extracted from document_chunks)
    """
    counts = {"assets": 0, "faults": 0, "procedures": 0, "rules": 0, "errors": 0}
    sb = get_supabase()

    # Phase 1: Assets → :Asset nodes
    assets = sb.table("assets_registry").select("*").eq("workspace_id", workspace_id).execute()
    for row in assets.data:
        try:
            await neo4j_client.run_query(
                """
                MERGE (a:Asset {workspace_id: $workspace_id, tag: $tag})
                SET a.symbol_class = $symbol_class,
                    a.created_at = coalesce(a.created_at, datetime())
                """,
                {
                    "workspace_id": workspace_id,
                    "tag": row["asset_tag"],
                    "symbol_class": row.get("symbol_class"),
                },
            )
            counts["assets"] += 1
        except Exception as e:
            logger.warning("Failed to sync asset %s: %s", row["asset_tag"], e)
            counts["errors"] += 1

    # Phase 2: Maintenance logs → :FaultEvent nodes + HAD_FAULT
    # BUG FIX: Use MERGE for Asset node (not MATCH) so faults aren't orphaned
    # when the asset tag from CSV doesn't yet have a corresponding assets_registry entry
    logs = (
        sb.table("maintenance_logs")
        .select("*")
        .eq("workspace_id", workspace_id)
        .eq("synced_to_graph", False)
        .execute()
    )

    # Fetch document names mapping to populate source_file
    if logs.data:
        doc_ids = list({r["document_id"] for r in logs.data if r.get("document_id")})
        doc_map = {}
        if doc_ids:
            docs = sb.table("documents").select("id, file_name").in_("id", doc_ids).execute()
            for d in docs.data:
                doc_map[d["id"]] = d["file_name"]

        for row in logs.data:
            try:
                await neo4j_client.run_query(
                    """
                    MERGE (a:Asset {workspace_id: $workspace_id, tag: $asset_tag})
                    MERGE (f:FaultEvent {id: $fault_id})
                    SET f.workspace_id = $workspace_id,
                        f.event_date = $event_date,
                        f.description = $description,
                        f.resolution = $resolution,
                        f.maintenance_log_id = $fault_id,
                        f.document_id = $document_id,
                        f.source_file = $source_file
                    MERGE (a)-[:HAD_FAULT]->(f)
                    """,
                    {
                        "workspace_id": workspace_id,
                        "asset_tag": row["asset_tag"],
                        "fault_id": row["id"],
                        "event_date": row.get("event_date"),
                        "description": row.get("description"),
                        "resolution": row.get("resolution"),
                        "document_id": row.get("document_id"),
                        "source_file": doc_map.get(row.get("document_id")),
                    },
                )
                # Mark synced only AFTER successful write
                sb.table("maintenance_logs").update({"synced_to_graph": True}).eq("id", row["id"]).execute()
                counts["faults"] += 1
            except Exception as e:
                logger.warning("Failed to sync fault log %s: %s", row["id"], e)
                counts["errors"] += 1

    # Phase 3: LLM-assisted extraction → :Procedure / :RegulatoryRule
    # BUG FIX: Only process chunks from documents not yet graph-synced
    # to avoid duplicate nodes and wasted LLM calls
    unsynced_docs = (
        sb.table("documents")
        .select("id")
        .eq("workspace_id", workspace_id)
        .eq("graph_completed", False)
        .in_("document_type", ["OEM", "SOP", "FACTORIES_ACT"])
        .execute()
    )
    unsynced_doc_ids = [d["id"] for d in (unsynced_docs.data or [])]

    if unsynced_doc_ids:
        chunks = (
            sb.table("document_chunks")
            .select("id, document_id, chunk_text, page_number, document_type, source_file")
            .eq("workspace_id", workspace_id)
            .in_("document_id", unsynced_doc_ids)
            .execute()
        )

        for chunk_row in (chunks.data or []):
            try:
                extraction = await _extract_graph_entities(chunk_row, workspace_id)
                if extraction:
                    c = await _write_extraction_to_graph(extraction, chunk_row, workspace_id)
                    counts["procedures"] += c.get("procedures", 0)
                    counts["rules"] += c.get("rules", 0)
            except Exception as e:
                logger.warning("Graph extraction failed for chunk %s: %s", chunk_row["id"], e)
                counts["errors"] += 1
                continue

    # Mark all documents as graph-synced
    docs = sb.table("documents").select("id").eq("workspace_id", workspace_id).execute()
    for d in docs.data:
        sb.table("documents").update({"graph_completed": True}).eq("id", d["id"]).execute()

    logger.info("Graph sync for workspace %s: %s", workspace_id, counts)
    return counts


async def _extract_graph_entities(
    chunk_row: dict[str, Any],
    workspace_id: str,
) -> dict | None:
    """
    Ask the LLM to extract structured entities from a document chunk.

    Returns a dict like:
    {
      "asset_tags": ["PMP-101"],
      "type": "procedure" | "regulatory_rule",
      "summary": "...",
      "clause_ref": "Section 21" (only for regulatory)
    }
    """
    user_prompt = (
        f"Document type: {chunk_row['document_type']}\n"
        f"Source file: {chunk_row['source_file']}\n"
        f"Page: {chunk_row['page_number']}\n\n"
        f"Text:\n{chunk_row['chunk_text']}"
    )

    result = await llm.chat_completion(
        system_prompt=GRAPH_EXTRACTION_PROMPT,
        user_prompt=user_prompt,
        temperature=0.1,
    )

    try:
        # Strip markdown fences if present
        raw: str = result.data
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1].rsplit("```", 1)[0]
        parsed = json.loads(raw)
        # Skip if no asset tags found
        if not parsed.get("asset_tags"):
            return None
        return parsed
    except (json.JSONDecodeError, KeyError):
        return None


async def _write_extraction_to_graph(
    extraction: dict,
    chunk_row: dict[str, Any],
    workspace_id: str,
) -> dict[str, int]:
    """Write extracted entities as graph nodes + relationships."""
    counts = {"procedures": 0, "rules": 0}
    entity_type = extraction.get("type", "").lower()
    summary = extraction.get("summary", "")
    asset_tags = extraction.get("asset_tags", [])

    for asset_tag in asset_tags:
        node_id = str(uuid.uuid4())

        if entity_type == "procedure":
            await neo4j_client.run_query(
                """
                MATCH (a:Asset {workspace_id: $workspace_id, tag: $asset_tag})
                MERGE (p:Procedure {id: $procedure_id})
                SET p.workspace_id = $workspace_id,
                    p.summary = $summary,
                    p.document_id = $document_id,
                    p.page_number = $page_number
                MERGE (a)-[:DOCUMENTED_IN]->(p)
                """,
                {
                    "workspace_id": workspace_id,
                    "asset_tag": asset_tag,
                    "procedure_id": node_id,
                    "summary": summary,
                    "document_id": chunk_row["document_id"],
                    "page_number": chunk_row["page_number"],
                },
            )
            counts["procedures"] += 1

        elif entity_type in ("regulatory_rule", "regulation"):
            clause_ref = extraction.get("clause_ref", "")
            await neo4j_client.run_query(
                """
                MATCH (a:Asset {workspace_id: $workspace_id, tag: $asset_tag})
                MERGE (r:RegulatoryRule {id: $rule_id})
                SET r.workspace_id = $workspace_id,
                    r.clause_ref = $clause_ref,
                    r.summary = $summary,
                    r.document_id = $document_id,
                    r.page_number = $page_number
                MERGE (a)-[:GOVERNED_BY]->(r)
                """,
                {
                    "workspace_id": workspace_id,
                    "asset_tag": asset_tag,
                    "rule_id": node_id,
                    "clause_ref": clause_ref,
                    "summary": summary,
                    "document_id": chunk_row["document_id"],
                    "page_number": chunk_row["page_number"],
                },
            )
            counts["rules"] += 1

    # Cross-link: if a procedure references regulatory rules
    linked_rules = extraction.get("linked_regulatory_refs", [])
    if entity_type == "procedure" and linked_rules:
        for rule_clause in linked_rules:
            await neo4j_client.run_query(
                """
                MATCH (p:Procedure {id: $procedure_id})
                MATCH (r:RegulatoryRule {workspace_id: $workspace_id})
                WHERE r.clause_ref CONTAINS $clause_ref
                MERGE (p)-[:REQUIRES]->(r)
                """,
                {
                    "procedure_id": node_id,
                    "workspace_id": workspace_id,
                    "clause_ref": rule_clause,
                },
            )

    return counts
