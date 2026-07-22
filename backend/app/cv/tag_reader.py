"""
OCR tag reader — reads alphanumeric P&ID asset tags near detected symbols.

YOLO finds *where* a symbol is; this module reads the text *next* to it
(e.g. "PMP-101", "VLV-205") using EasyOCR.

Strategy:
    For each detected bbox, expand a search region to the right and above
    (where tags typically appear on P&ID diagrams), crop, OCR, and pattern-
    match against common P&ID tag formats.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import numpy as np

from app.models import DetectedSymbol

logger = logging.getLogger(__name__)

# Lazy-loaded singleton — EasyOCR is heavy
_reader = None

# P&ID tag patterns: 2-4 uppercase letters, dash, 2-4 digits
# Examples: PMP-101, VLV-205, HX-301, FIT-100A, TT-2001
_TAG_PATTERN = re.compile(
    r"\b([A-Z]{2,5}[-–]?\d{2,5}[A-Z]?)\b"
)


def _load_reader():
    """Load EasyOCR reader (lazy singleton)."""
    global _reader
    if _reader is not None:
        return _reader

    import easyocr
    _reader = easyocr.Reader(["en"], gpu=False, verbose=False)
    logger.info("EasyOCR reader initialized")
    return _reader


def read_tags(
    image_path: str | Path,
    detections: list[DetectedSymbol],
    *,
    search_expansion: float = 1.5,
) -> list[DetectedSymbol]:
    """
    Attempt to read the asset tag text near each detected symbol.

    Modifies the `asset_tag` field on each DetectedSymbol in-place
    and returns the same list.

    Args:
        image_path: Path to the original full-page P&ID image.
        detections: List of YOLO detections (with normalized bboxes).
        search_expansion: How much to expand the search region (multiplier).

    Returns:
        The same detections list, with `asset_tag` populated where found.
    """
    if not detections:
        return detections

    reader = _load_reader()

    # Load image as numpy array
    from PIL import Image
    img = Image.open(image_path).convert("RGB")
    img_array = np.array(img)
    img_h, img_w = img_array.shape[:2]

    # Track assigned tags to avoid duplicates
    used_tags: set[str] = set()
    class_counters: dict[str, int] = {}

    for det in detections:
        # Convert normalized bbox back to pixel coordinates
        px = int(det.bbox_x * img_w)
        py = int(det.bbox_y * img_h)
        pw = int(det.bbox_width * img_w)
        ph = int(det.bbox_height * img_h)

        # Expand search region: look right and above the symbol
        expand_w = int(pw * search_expansion)
        expand_h = int(ph * search_expansion)

        # Search region: extends right from the symbol center, and
        # extends above by half the expansion
        crop_x1 = max(0, px - expand_w // 4)
        crop_y1 = max(0, py - expand_h)
        crop_x2 = min(img_w, px + pw + expand_w)
        crop_y2 = min(img_h, py + ph + expand_h // 4)

        crop = img_array[crop_y1:crop_y2, crop_x1:crop_x2]

        # Skip tiny crops that would produce garbage OCR
        if crop.shape[0] < 10 or crop.shape[1] < 10:
            det.asset_tag = _fallback_tag(det.symbol_class, class_counters)
            continue

        # Run OCR on the cropped region
        try:
            ocr_results = reader.readtext(crop, detail=0, paragraph=False)
        except Exception as e:
            logger.warning("OCR failed for region: %s", e)
            det.asset_tag = _fallback_tag(det.symbol_class, class_counters)
            continue

        # Join all detected text and search for tag patterns
        full_text = " ".join(ocr_results).upper()
        matches = _TAG_PATTERN.findall(full_text)

        # Pick the first unused match
        tag = None
        for candidate in matches:
            # Normalize: ensure dash separator
            normalized = _normalize_tag(candidate)
            if normalized not in used_tags:
                tag = normalized
                break

        if tag:
            det.asset_tag = tag
            used_tags.add(tag)
        else:
            det.asset_tag = _fallback_tag(det.symbol_class, class_counters)

    logger.info(
        "Tag reading complete: %d/%d symbols tagged via OCR",
        sum(1 for d in detections if not d.asset_tag.startswith("UNKNOWN")),
        len(detections),
    )
    return detections


def _normalize_tag(raw: str) -> str:
    """Normalize a raw OCR tag match (ensure dash separator)."""
    # Insert dash if missing between letters and digits
    if "-" not in raw and "–" not in raw:
        match = re.match(r"([A-Z]+)(\d+[A-Z]?)", raw)
        if match:
            return f"{match.group(1)}-{match.group(2)}"
    return raw.replace("–", "-")


def _fallback_tag(symbol_class: str, counters: dict[str, int]) -> str:
    """Generate a fallback tag when OCR can't find one."""
    counters[symbol_class] = counters.get(symbol_class, 0) + 1
    prefix = symbol_class.upper().replace("_", "-")[:8]
    return f"UNKNOWN-{prefix}-{counters[symbol_class]:03d}"
