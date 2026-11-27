"""
Shared P&ID CV pipeline & persistence helpers.

Provides a single entry point for running symbol detection + EasyOCR text
detection + PaddleOCR recognition + spatial association, plus shared
Supabase Storage upload and database persistence used by both
`routers/detect.py` and `services/ingest_service.py`.
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.cv.association import associate_symbols_and_tags
from app.cv.detector import detect_symbols, get_active_detector_name
from app.cv.tag_reader import detect_text_regions
from app.models import DetectedSymbol, PIDProcessingResult

logger = logging.getLogger(__name__)


def run_pid_cv_on_image(
    image_path: str | Path,
    *,
    detector_name: str | None = None,
    confidence_threshold: float | None = None,
) -> PIDProcessingResult:
    """
    Execute the complete P&ID CV pipeline on one image:
      1. Symbol detection (Faster R-CNN or YOLO via config)
      2. Text region detection (EasyOCR) + recognition (PaddleOCR)
      3. Spatial candidate-ranking association
    """
    settings = get_settings()
    active_detector = get_active_detector_name(detector_name)

    detections = detect_symbols(
        image_path,
        confidence_threshold=confidence_threshold,
        detector_name=active_detector,
    )

    if not detections:
        return PIDProcessingResult(
            detections=[],
            text_regions=[],
            matched_count=0,
            ambiguous_count=0,
            unmatched_count=0,
            detector_model=active_detector,
        )

    text_regions = detect_text_regions(image_path)
    summary = associate_symbols_and_tags(
        detections,
        text_regions,
        max_distance=settings.ASSOCIATION_MAX_DISTANCE,
        min_score=settings.ASSOCIATION_MIN_SCORE,
        ambiguity_margin=settings.ASSOCIATION_AMBIGUITY_MARGIN,
    )

    return PIDProcessingResult(
        detections=summary.detections,
        text_regions=text_regions,
        matched_count=len(summary.matched_indices),
        ambiguous_count=len(summary.ambiguous_indices),
        unmatched_count=len(summary.unmatched_indices),
        detector_model=active_detector,
    )


def upload_to_storage(
    sb: Any,
    bucket_path: str,
    file_bytes: bytes,
    content_type: str = "image/png",
    bucket_name: str = "documents",
) -> str | None:
    """Upload bytes to Supabase Storage and return the public URL (or None on error)."""
    try:
        try:
            sb.storage.get_bucket(bucket_name)
        except Exception:
            sb.storage.create_bucket(bucket_name, options={"public": True})
            logger.info("Created Supabase Storage bucket: %s", bucket_name)

        sb.storage.from_(bucket_name).upload(
            bucket_path,
            file_bytes,
            {"content-type": content_type, "upsert": "true"},
        )
        return sb.storage.from_(bucket_name).get_public_url(bucket_path)
    except Exception as e:
        logger.warning("Failed to upload %s to Supabase Storage: %s", bucket_path, e)
        return None


def _is_missing_schema_error(exc: Exception) -> bool:
    """True when PostgREST reports an unmigrated column or table."""
    msg = str(exc)
    return any(
        code in msg
        for code in ("PGRST204", "PGRST205", "42703", "42P01", "does not exist", "Could not find")
    )


def persist_pid_detections(
    sb: Any,
    *,
    workspace_id: str,
    document_id: str,
    page_number: int,
    page_image_url: str | None,
    detections: list[DetectedSymbol],
) -> dict[str, int]:
    """
    Persist P&ID CV outputs cleanly:
      - ALL detections (matched, ambiguous, unmatched) -> `pid_detections`
      - ONLY matched detections with valid `asset_tag` -> `assets_registry`

    Never inserts UNKNOWN-* or ambiguous detections into `assets_registry`.
    """
    if not detections:
        return {"pid_detections_saved": 0, "assets_registry_saved": 0}

    # 1. Insert all raw/classified detections into pid_detections
    raw_rows = [
        {
            "id": str(uuid.uuid4()),
            "workspace_id": workspace_id,
            "document_id": document_id,
            "page_number": page_number,
            "symbol_class": d.symbol_class,
            "raw_class": d.raw_class,
            "bbox_x": d.bbox_x,
            "bbox_y": d.bbox_y,
            "bbox_width": d.bbox_width,
            "bbox_height": d.bbox_height,
            "image_width": d.image_width,
            "image_height": d.image_height,
            "confidence": d.confidence,
            "detector_model": d.detector_model,
            "asset_tag": d.asset_tag or None,
            "ocr_text": d.ocr_text or None,
            "ocr_confidence": d.ocr_confidence,
            "association_score": d.association_score,
            "association_status": d.association_status or "unmatched",
            "page_image_url": page_image_url,
        }
        for d in detections
    ]

    pid_saved = 0
    try:
        for i in range(0, len(raw_rows), 50):
            sb.table("pid_detections").insert(raw_rows[i : i + 50]).execute()
        pid_saved = len(raw_rows)
    except Exception as e:
        if _is_missing_schema_error(e):
            logger.warning(
                "pid_detections table missing — run database/migration_cv_upgrade.sql (%s)",
                e,
            )
        else:
            raise

    # 2. Upsert ONLY matched detections with valid tags into assets_registry
    matched = [
        d for d in detections
        if d.association_status == "matched" and d.asset_tag
    ]

    unique_rows: dict[tuple, dict[str, Any]] = {}
    for d in matched:
        key = (workspace_id, d.asset_tag, document_id, page_number)
        candidate_rank = (d.association_score, d.confidence)
        existing = unique_rows.get(key)
        if existing is None or candidate_rank > (
            existing["association_score"], existing["confidence"]
        ):
            unique_rows[key] = {
                "id": str(uuid.uuid4()),
                "workspace_id": workspace_id,
                "document_id": document_id,
                "asset_tag": d.asset_tag,
                "symbol_class": d.symbol_class,
                "raw_class": d.raw_class,
                "bbox_x": d.bbox_x,
                "bbox_y": d.bbox_y,
                "bbox_width": d.bbox_width,
                "bbox_height": d.bbox_height,
                "page_number": page_number,
                "image_width": d.image_width,
                "image_height": d.image_height,
                "confidence": d.confidence,
                "detector_model": d.detector_model,
                "ocr_confidence": d.ocr_confidence,
                "association_score": d.association_score,
                "association_status": d.association_status,
                "page_image_url": page_image_url,
            }

    deduped = list(unique_rows.values())
    if deduped:
        try:
            for i in range(0, len(deduped), 50):
                sb.table("assets_registry").upsert(
                    deduped[i : i + 50],
                    on_conflict="workspace_id,asset_tag,document_id,page_number",
                ).execute()
        except Exception as e:
            if _is_missing_schema_error(e):
                logger.warning(
                    "Extended assets_registry columns missing — run database/migration_cv_upgrade.sql. "
                    "Falling back to base columns (%s)",
                    e,
                )
                base_keys = {
                    "id", "workspace_id", "document_id", "asset_tag",
                    "symbol_class", "bbox_x", "bbox_y", "bbox_width",
                    "bbox_height", "page_number", "image_width",
                    "image_height", "confidence",
                }
                base_rows = [{k: row[k] for k in base_keys} for row in deduped]
                for i in range(0, len(base_rows), 50):
                    sb.table("assets_registry").upsert(
                        base_rows[i : i + 50],
                        on_conflict="workspace_id,asset_tag,document_id,page_number",
                    ).execute()
            else:
                raise

    return {
        "pid_detections_saved": pid_saved,
        "assets_registry_saved": len(deduped),
    }


def get_existing_completed_pid(sb: Any, workspace_id: str) -> dict[str, Any] | None:
    """Return the latest completed PID document row for a workspace, or None."""
    result = (
        sb.table("documents")
        .select("id, file_name, storage_path, page_count, metadata, created_at")
        .eq("workspace_id", workspace_id)
        .eq("document_type", "PID")
        .eq("processing_status", "completed")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    return result.data[0] if result.data else None


def fetch_latest_pid_with_detections(sb: Any, workspace_id: str) -> dict[str, Any]:
    """
    Fetch the workspace's latest completed P&ID document and all saved detections.

    Reads from `pid_detections` first (includes matched, ambiguous, and unmatched),
    and falls back to `assets_registry` if `pid_detections` is missing or empty.
    """
    doc = get_existing_completed_pid(sb, workspace_id)
    if not doc:
        return {
            "document_id": None,
            "file_name": None,
            "image_url": None,
            "page_number": 1,
            "detector_model": None,
            "detections": [],
            "count": 0,
            "matched_count": 0,
            "ambiguous_count": 0,
            "unmatched_count": 0,
        }

    doc_id = doc["id"]
    meta = doc.get("metadata") or {}
    if isinstance(meta, str):
        import json
        try:
            meta = json.loads(meta)
        except Exception:
            meta = {}

    page_images = meta.get("page_images") or {}
    image_url = page_images.get("1") or doc.get("storage_path")
    detector_model = meta.get("detector_model")

    rows: list[dict[str, Any]] = []
    from_pid_table = False
    try:
        res = (
            sb.table("pid_detections")
            .select("*")
            .eq("workspace_id", workspace_id)
            .eq("document_id", doc_id)
            .order("page_number", desc=False)
            .execute()
        )
        rows = res.data or []
        from_pid_table = bool(rows)
    except Exception as e:
        if not _is_missing_schema_error(e):
            raise

    if not rows:
        res = (
            sb.table("assets_registry")
            .select("*")
            .eq("workspace_id", workspace_id)
            .eq("document_id", doc_id)
            .order("page_number", desc=False)
            .execute()
        )
        rows = res.data or []

    detections = []
    matched_count = 0
    ambiguous_count = 0
    unmatched_count = 0

    for r in rows:
        status = r.get("association_status") or ("matched" if r.get("asset_tag") else "unmatched")
        if status == "matched":
            matched_count += 1
        elif status == "ambiguous":
            ambiguous_count += 1
        else:
            unmatched_count += 1

        det_model = r.get("detector_model") or detector_model or ""
        if not detector_model and det_model:
            detector_model = det_model

        if not image_url and r.get("page_image_url"):
            image_url = r["page_image_url"]

        detections.append({
            "asset_tag": r.get("asset_tag") or "",
            "ocr_text": r.get("ocr_text") or (r.get("asset_tag") if from_pid_table else "") or "",
            "symbol_class": r.get("symbol_class") or "",
            "raw_class": r.get("raw_class") or r.get("symbol_class") or "",
            "confidence": float(r.get("confidence") or 0),
            "detector_model": det_model,
            "ocr_confidence": float(r.get("ocr_confidence") or 0),
            "association_score": float(r.get("association_score") or 0),
            "association_status": status,
            "page_number": r.get("page_number") or 1,
            "bbox": {
                "x": float(r.get("bbox_x") or 0),
                "y": float(r.get("bbox_y") or 0),
                "width": float(r.get("bbox_width") or 0),
                "height": float(r.get("bbox_height") or 0),
            },
            "image_size": {
                "width": r.get("image_width") or 0,
                "height": r.get("image_height") or 0,
            },
        })

    return {
        "document_id": doc_id,
        "file_name": doc.get("file_name"),
        "image_url": image_url,
        "page_number": 1,
        "detector_model": detector_model or "fasterrcnn",
        "detections": detections,
        "count": len(detections),
        "matched_count": matched_count,
        "ambiguous_count": ambiguous_count,
        "unmatched_count": unmatched_count,
    }
