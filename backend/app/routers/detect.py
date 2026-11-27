"""
Detection API endpoint.

  POST /detect/pid — run symbol detection + EasyOCR text detection +
                     PaddleOCR recognition + spatial association on a P&ID
                     diagram image, saving all detections to `pid_detections`
                     and verified tagged assets to `assets_registry`.
"""

from __future__ import annotations

import logging
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.cv.pipeline import (
    fetch_latest_pid_with_detections,
    get_existing_completed_pid,
    persist_pid_detections,
    run_pid_cv_on_image,
    upload_to_storage,
)
from app.db.supabase import get_supabase

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/pid/{workspace_id}")
async def get_latest_pid_detections(workspace_id: str):
    """Return the workspace's latest P&ID image and persisted detection table."""
    sb = get_supabase()
    return fetch_latest_pid_with_detections(sb, workspace_id)


@router.post("/pid")
async def detect_pid_symbols(
    workspace_id: str = Form(...),
    document_id: str = Form(default=None),
    page_number: int = Form(default=1),
    detector: str = Form(default=None),
    file: UploadFile = File(...),
):
    """
    Run symbol detection + OCR tag recognition + spatial association on a P&ID image.

    Enforces 1 P&ID diagram per workspace.
    1. Symbol detector (Faster R-CNN or YOLO via config/override) detects symbols
    2. EasyOCR detects candidate text bounding boxes across the full image
    3. PaddleOCR (recognition-only) reads text from each crop
    4. Spatial association links symbols with tags (matched / ambiguous / unmatched)
    5. All detections -> `pid_detections`; matched assets only -> `assets_registry`
    """
    sb = get_supabase()
    existing_pid = get_existing_completed_pid(sb, workspace_id)
    if existing_pid and existing_pid["id"] != document_id:
        raise HTTPException(
            status_code=409,
            detail=(
                "This workspace already has a P&ID diagram uploaded "
                f"({existing_pid.get('file_name') or 'existing P&ID'}). "
                "Only 1 P&ID per workspace is allowed right now — switch to or create a new workspace to upload another."
            ),
        )

    suffix = Path(file.filename or "image.png").suffix or ".png"
    content = await file.read()
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(content)
        tmp_path = tmp.name

    try:
        cv_result = run_pid_cv_on_image(tmp_path, detector_name=detector)
        detections = cv_result.detections

        if not detections:
            return {
                "detections": [],
                "count": 0,
                "matched_count": 0,
                "ambiguous_count": 0,
                "unmatched_count": 0,
                "detector_model": cv_result.detector_model,
                "message": "No symbols detected in the image.",
            }

        sb = get_supabase()
        doc_id = document_id or str(uuid.uuid4())
        file_name = file.filename or f"uploaded_image{suffix}"

        file_path_in_bucket = f"pids/{doc_id}/page_{page_number}{suffix}"
        public_url = upload_to_storage(
            sb,
            bucket_path=file_path_in_bucket,
            file_bytes=content,
            content_type=file.content_type or "image/png",
        )
        storage_url = public_url or file_path_in_bucket

        if not document_id:
            sb.table("documents").insert({
                "id": doc_id,
                "workspace_id": workspace_id,
                "file_name": file_name,
                "document_type": "PID",
                "storage_path": storage_url,
                "page_count": 1,
                "processing_status": "completed",
                "cv_completed": True,
                "metadata": {
                    "page_images": {str(page_number): storage_url},
                    "detector_model": cv_result.detector_model,
                },
            }).execute()
        else:
            sb.table("documents").update({
                "storage_path": storage_url,
                "processing_status": "completed",
                "cv_completed": True,
            }).eq("id", doc_id).execute()

        counts = persist_pid_detections(
            sb,
            workspace_id=workspace_id,
            document_id=doc_id,
            page_number=page_number,
            page_image_url=public_url,
            detections=detections,
        )

        logger.info(
            "Saved %d pid_detections and %d matched assets_registry rows (workspace=%s, detector=%s)",
            counts["pid_detections_saved"],
            counts["assets_registry_saved"],
            workspace_id,
            cv_result.detector_model,
        )

        return {
            "detections": [
                {
                    "asset_tag": d.asset_tag,
                    "ocr_text": d.ocr_text,
                    "symbol_class": d.symbol_class,
                    "raw_class": d.raw_class,
                    "confidence": d.confidence,
                    "detector_model": d.detector_model,
                    "ocr_confidence": d.ocr_confidence,
                    "association_score": d.association_score,
                    "association_status": d.association_status,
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
            "matched_count": cv_result.matched_count,
            "ambiguous_count": cv_result.ambiguous_count,
            "unmatched_count": cv_result.unmatched_count,
            "detector_model": cv_result.detector_model,
            "document_id": doc_id,
            "page_number": page_number,
            "image_url": public_url,
        }
    finally:
        Path(tmp_path).unlink(missing_ok=True)
