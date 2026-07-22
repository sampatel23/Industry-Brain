"""
Ingestion API endpoints.

  POST /ingest/pdf          — upload + process a PDF document
  POST /ingest/csv          — upload + process a maintenance CSV
  POST /ingest/sync-graph   — sync Postgres data into Neo4j graph
"""

from __future__ import annotations

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel

from app.models import DocumentType
from app.services import ingest_service

router = APIRouter()


class SyncGraphRequest(BaseModel):
    workspace_id: str


@router.post("/pdf")
async def ingest_pdf(
    file: UploadFile = File(...),
    workspace_id: str = Form(...),
    document_type: DocumentType = Form(...),
):
    """
    Upload and ingest a PDF document.

    Chunks the PDF (paragraph-aware), generates embeddings, and stores
    everything in document_chunks. Supports OEM manuals, SOPs,
    Factories Act, and P&ID legend text.
    """
    file_bytes = await file.read()
    result = await ingest_service.ingest_pdf(
        workspace_id=workspace_id,
        file_name=file.filename or "unknown.pdf",
        file_bytes=file_bytes,
        document_type=document_type,
    )
    return result


@router.post("/csv")
async def ingest_csv(
    file: UploadFile = File(...),
    workspace_id: str = Form(...),
):
    """
    Upload and ingest a maintenance CSV.

    Parses rows into maintenance_logs with flexible column-name matching.
    """
    file_bytes = await file.read()
    result = await ingest_service.ingest_csv(
        workspace_id=workspace_id,
        file_name=file.filename or "unknown.csv",
        file_bytes=file_bytes,
    )
    return result


@router.post("/sync-graph")
async def sync_graph(body: SyncGraphRequest):
    """
    Sync all Postgres data for a workspace into the Neo4j knowledge graph.

    Creates Asset, FaultEvent, Procedure, and RegulatoryRule nodes
    with their relationships. Uses LLM-assisted entity extraction
    for procedure/regulation chunks.
    """
    result = await ingest_service.sync_to_graph(body.workspace_id)
    return result
