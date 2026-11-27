"""
P&ID symbol detector — configurable dispatcher (Faster R-CNN or YOLO).

Selects the detector backend via `Settings.PID_DETECTOR` ("fasterrcnn" or "yolo")
or an explicit `detector_name` argument, returning a uniform `list[DetectedSymbol]`.

Weights:
  - Faster R-CNN: backend/app/cv/weights/fasterrcnn_digitizepid_best.pth
  - YOLO:         backend/app/cv/weights/best.pt
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.config import get_settings
from app.cv.taxonomy import MERGED_TAXONOMY, merge_class  # noqa: F401
from app.models import DetectedSymbol

logger = logging.getLogger(__name__)

_YOLO_WEIGHTS_PATH = Path(__file__).parent / "weights" / "best.pt"

# Lazy-loaded YOLO singleton — avoids import-time GPU/CPU allocation
_yolo_model = None

MIN_CONFIDENCE = 0.25


def get_active_detector_name(detector_name: str | None = None) -> str:
    """Resolve the active symbol detector name ('fasterrcnn' or 'yolo')."""
    raw = detector_name or get_settings().PID_DETECTOR
    normalized = raw.strip().lower()
    if normalized in ("fasterrcnn", "faster_rcnn", "frcnn"):
        return "fasterrcnn"
    if normalized == "yolo":
        return "yolo"
    raise ValueError(
        f"Unsupported PID_DETECTOR='{raw}'. Expected 'fasterrcnn' or 'yolo'."
    )


def _load_yolo_model():
    """Load YOLO model weights (lazy singleton)."""
    global _yolo_model
    if _yolo_model is not None:
        return _yolo_model

    if not _YOLO_WEIGHTS_PATH.exists():
        raise FileNotFoundError(
            f"YOLO weights not found at {_YOLO_WEIGHTS_PATH}. "
            "Copy your trained best.pt into backend/app/cv/weights/"
        )

    from ultralytics import YOLO
    _yolo_model = YOLO(str(_YOLO_WEIGHTS_PATH))
    logger.info("YOLO model loaded from %s", _YOLO_WEIGHTS_PATH)
    return _yolo_model


def detect_symbols_yolo(
    image_path: str | Path,
    *,
    confidence_threshold: float = MIN_CONFIDENCE,
) -> list[DetectedSymbol]:
    """Run YOLOv8 inference on a P&ID diagram image."""
    model = _load_yolo_model()
    results = model.predict(
        source=str(image_path),
        conf=confidence_threshold,
        verbose=False,
    )

    if not results or len(results) == 0:
        logger.info("YOLO: no detections on %s", image_path)
        return []

    result = results[0]
    img_h, img_w = result.orig_shape
    class_names: dict[int, str] = result.names

    detections: list[DetectedSymbol] = []

    for box in result.boxes:
        raw_class = class_names.get(int(box.cls[0]), "unknown")
        conf = float(box.conf[0])

        # xywh format: center_x, center_y, width, height (pixel values)
        cx, cy, bw, bh = box.xywh[0].tolist()

        norm_x = (cx - bw / 2) / img_w
        norm_y = (cy - bh / 2) / img_h
        norm_w = bw / img_w
        norm_h = bh / img_h

        merged_class = merge_class(raw_class)

        detections.append(DetectedSymbol(
            symbol_class=merged_class,
            raw_class=raw_class,
            confidence=round(conf, 4),
            bbox_x=round(norm_x, 6),
            bbox_y=round(norm_y, 6),
            bbox_width=round(norm_w, 6),
            bbox_height=round(norm_h, 6),
            image_width=img_w,
            image_height=img_h,
            detector_model="yolo",
        ))

    logger.info(
        "YOLO: %d detections on %s (img %dx%d, threshold=%.2f)",
        len(detections), image_path, img_w, img_h, confidence_threshold,
    )
    return detections


def detect_symbols(
    image_path: str | Path,
    *,
    confidence_threshold: float | None = None,
    detector_name: str | None = None,
) -> list[DetectedSymbol]:
    """
    Run P&ID symbol inference using the configured detector backend.

    Args:
        image_path: Path to the image file (.jpg/.png).
        confidence_threshold: Optional score override. Defaults to backend config.
        detector_name: Optional detector override ('fasterrcnn' or 'yolo').

    Returns:
        List of DetectedSymbol with normalized bbox coordinates (0–1 range).
    """
    settings = get_settings()
    active = get_active_detector_name(detector_name)

    if active == "fasterrcnn":
        from app.cv.fasterrcnn_detector import detect_symbols as frcnn_detect
        thresh = (
            confidence_threshold
            if confidence_threshold is not None
            else settings.FRCNN_CONFIDENCE
        )
        return frcnn_detect(image_path, confidence_threshold=thresh)

    thresh = (
        confidence_threshold
        if confidence_threshold is not None
        else settings.YOLO_CONFIDENCE
    )
    return detect_symbols_yolo(image_path, confidence_threshold=thresh)
