"""
P&ID symbol detector — YOLO inference wrapper.

Loads the trained YOLOv8 model once (singleton) and runs inference
on P&ID diagram images, returning normalized bounding boxes and
symbol class labels.

The model weights file (best.pt) must exist at:
    backend/app/cv/weights/best.pt
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from app.models import DetectedSymbol

logger = logging.getLogger(__name__)

_WEIGHTS_PATH = Path(__file__).parent / "weights" / "best.pt"

# Lazy-loaded singleton — avoids import-time GPU allocation
_model = None


# ── 16-class merged taxonomy ────────────────────────────────────
# Maps the raw YOLO class names from data.yaml (32 classes) to
# the merged 16-class taxonomy used in PROJECT.md Appendix A.
# If your model was already trained on 16 classes, this mapping
# acts as an identity pass-through for those names.
MERGED_TAXONOMY: dict[str, str] = {
    # Isolation valves → generic_isolation_valve
    "gate_valve": "generic_isolation_valve",
    "plug_valve": "generic_isolation_valve",
    "ball_valve": "generic_isolation_valve",
    "ball_valve_alt": "generic_isolation_valve",
    "butterfly_valve": "generic_isolation_valve",
    "gate_valve_alt": "generic_isolation_valve",
    "globe_valve": "generic_isolation_valve",
    "relief_valve": "generic_isolation_valve",
    "gate_valve_shaded": "generic_isolation_valve",
    "ball_valve_small": "generic_isolation_valve",
    # Already-correct 16-class names (pass-through)
    "generic_isolation_valve": "generic_isolation_valve",
    "needle_valve_alt_a": "needle_valve_alt_a",
    "needle_valve_alt_b": "needle_valve_alt_b",
    "needle_valve": "needle_valve_alt_a",  # fold into alt_a
    "control_valve": "control_valve",
    "orifice_plate": "orifice_plate",
    "instrument_tap_a": "instrument_tap",
    "instrument_tap_b": "instrument_tap",
    "instrument_tap_c": "instrument_tap",
    "instrument_tap": "instrument_tap",
    "reducer": "reducer",
    "flange_connection": "flange_connection",
    "strainer": "strainer",
    "insulated_pipe_section": "insulated_pipe_section",
    "check_valve": "check_valve_alt",
    "check_valve_alt": "check_valve_alt",
    "motor_operated_valve": "motor_operated_valve",
    "instrument_bubble_type_a": "field_instrument_bubble",
    "instrument_bubble_type_b": "field_instrument_bubble",
    "instrument_bubble_type_c": "field_instrument_bubble",
    "instrument_bubble_type_d": "field_instrument_bubble",
    "field_instrument_bubble": "field_instrument_bubble",
    "local_panel_station": "local_panel_station",
    "special_instrument_diamond": "special_instrument_diamond",
    "equipment_tag_box": "equipment_tag_box",
}

MIN_CONFIDENCE = 0.25


def _load_model():
    """Load YOLO model weights (lazy singleton)."""
    global _model
    if _model is not None:
        return _model

    if not _WEIGHTS_PATH.exists():
        raise FileNotFoundError(
            f"YOLO weights not found at {_WEIGHTS_PATH}. "
            "Copy your trained best.pt into backend/app/cv/weights/"
        )

    from ultralytics import YOLO
    _model = YOLO(str(_WEIGHTS_PATH))
    logger.info("YOLO model loaded from %s", _WEIGHTS_PATH)
    return _model


def detect_symbols(
    image_path: str | Path,
    *,
    confidence_threshold: float = MIN_CONFIDENCE,
) -> list[DetectedSymbol]:
    """
    Run YOLO inference on a P&ID diagram image.

    Args:
        image_path: Path to the image file (.jpg/.png).
        confidence_threshold: Minimum confidence to keep a detection.

    Returns:
        List of DetectedSymbol with normalized bbox coordinates (0–1 range).
    """
    model = _load_model()
    results = model.predict(
        source=str(image_path),
        conf=confidence_threshold,
        verbose=False,
    )

    if not results or len(results) == 0:
        logger.info("No detections on %s", image_path)
        return []

    result = results[0]  # Single image → single result
    img_h, img_w = result.orig_shape  # (height, width)
    class_names: dict[int, str] = result.names  # {0: "gate_valve", ...}

    detections: list[DetectedSymbol] = []

    for box in result.boxes:
        raw_class = class_names.get(int(box.cls[0]), "unknown")
        conf = float(box.conf[0])

        # xywh format: center_x, center_y, width, height (pixel values)
        cx, cy, bw, bh = box.xywh[0].tolist()

        # Convert to top-left (x, y) normalized coordinates
        norm_x = (cx - bw / 2) / img_w
        norm_y = (cy - bh / 2) / img_h
        norm_w = bw / img_w
        norm_h = bh / img_h

        # Map to merged taxonomy
        merged_class = MERGED_TAXONOMY.get(raw_class, raw_class)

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
        ))

    logger.info(
        "Detected %d symbols on %s (img %dx%d)",
        len(detections), image_path, img_w, img_h,
    )
    return detections
