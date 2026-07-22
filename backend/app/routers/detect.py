"""
Detection API endpoint.

  POST /detect/pid — run YOLO + OCR on a P&ID diagram image and
                     save detected assets to assets_registry.
"""

from __future__ import annotations

import logging
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, UploadFile

from app.cv.detector import detect_symbols
from app.cv.tag_reader import read_tags
from app.db.supabase import get_supabase

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/pid")
async def detect_pid_symbols(
    workspace_id: str = Form(...),
    document_id: str = Form(default=None),
    page_number: int = Form(default=1),
    file: UploadFile = File(...),
):
    """
    Run symbol detection on a P&ID diagram image.

    1. YOLO detects symbols (class + bbox)
    2. EasyOCR reads asset tags near each detection
    3. Results are upserted into assets_registry

    Returns the full list of detections with tags and coordinates.
    """
    # Save uploaded file to a temp path for inference
    suffix = Path(file.filename or "image.png").suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        # Step 1: YOLO inference
        detections = detect_symbols(tmp_path)

        if not detections:
            return {
                "detections": [],
                "count": 0,
                "message": "No symbols detected in the image.",
            }

        # Step 2: OCR tag reading
        detections = read_tags(tmp_path, detections)

        sb = get_supabase()

        # Step 3: Generate document_id if not provided and insert to satisfy FK
        suffix = Path(file.filename or "image.png").suffix
        doc_id = document_id or str(uuid.uuid4())
        file_name = file.filename or f"uploaded_image{suffix}"
        
        # Upload to Supabase Storage
        file_path_in_bucket = f"pids/{doc_id}{suffix}"
        try:
            with open(tmp_path, "rb") as f:
                file_bytes = f.read()
            # Ensure the 'documents' bucket exists (creates on first run)
            try:
                sb.storage.get_bucket("documents")
            except Exception:
                sb.storage.create_bucket("documents", options={"public": True})
                logger.info("Created Supabase Storage bucket: documents")

            sb.storage.from_("documents").upload(
                file_path_in_bucket, 
                file_bytes, 
                {"content-type": file.content_type or "image/jpeg", "upsert": "true"}
            )
        except Exception as e:
            logger.warning("Failed to upload image to Supabase Storage: %s", e)
            
        public_url = sb.storage.from_("documents").get_public_url(file_path_in_bucket)

        if not document_id:
            # Insert document record with completed status (detection is done by the time we return)
            sb.table("documents").insert({
                "id": doc_id,
                "workspace_id": workspace_id,
                "file_name": file_name,
                "document_type": "PID",
                "storage_path": public_url,
                "processing_status": "completed",
                "cv_completed": True,
            }).execute()
        else:
            # Update storage path and mark as completed
            sb.table("documents").update({
                "storage_path": public_url,
                "processing_status": "completed",
                "cv_completed": True,
            }).eq("id", doc_id).execute()
            
        rows = [
            {
                "id": str(uuid.uuid4()),
                "workspace_id": workspace_id,
                "document_id": doc_id,
                "asset_tag": det.asset_tag,
                "symbol_class": det.symbol_class,
                "bbox_x": det.bbox_x,
                "bbox_y": det.bbox_y,
                "bbox_width": det.bbox_width,
                "bbox_height": det.bbox_height,
                "page_number": page_number,
                "image_width": det.image_width,
                "image_height": det.image_height,
                "confidence": det.confidence,
            }
            for det in detections
        ]

        # Deduplicate rows by unique key to prevent Postgres ON CONFLICT errors
        # If multiple symbols share the same tag (e.g., OCR fallback), keep the highest confidence one.
        unique_rows = {}
        for row in rows:
            key = (row["workspace_id"], row["asset_tag"], row["document_id"], row["page_number"])
            if key not in unique_rows or row["confidence"] > unique_rows[key]["confidence"]:
                unique_rows[key] = row
        deduped_rows = list(unique_rows.values())

        # Upsert in batches of 50
        for i in range(0, len(deduped_rows), 50):
            batch = deduped_rows[i : i + 50]
            sb.table("assets_registry").upsert(
                batch,
                on_conflict="workspace_id,asset_tag,document_id,page_number",
            ).execute()

        logger.info(
            "Saved %d detections to assets_registry for workspace %s",
            len(detections), workspace_id,
        )

        # Step 5: Return results
        return {
            "detections": [
                {
                    "asset_tag": d.asset_tag,
                    "symbol_class": d.symbol_class,
                    "raw_class": d.raw_class,
                    "confidence": d.confidence,
                    "bbox": {
                        "x": d.bbox_x,
                        "y": d.bbox_y,
                        "width": d.bbox_width,
                        "height": d.bbox_height,
                    },
                    "image_size": {
                        "width": d.image_width,
                        "height": d.image_height,
                    },
                }
                for d in detections
            ],
            "count": len(detections),
            "document_id": doc_id,
        }

    finally:
        # Clean up temp file
        Path(tmp_path).unlink(missing_ok=True)
