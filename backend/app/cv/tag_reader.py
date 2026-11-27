"""
OCR tag reader — EasyOCR text detection + PaddleOCR recognition-only.

Architecture:
  1. EasyOCR (`reader.detect`) runs text detection ONLY on the full P&ID image
     to locate bounding boxes of candidate text regions.
  2. Each detected text bounding box is cropped from the original image.
  3. PaddleOCR (`recognize_crop`, det=False, rec=True, cls=False) runs
     recognition ONLY on each crop (per OCR2.ipynb).
  4. Extracted text is normalized and checked against P&ID instrument/equipment
     tag patterns without fabricating UNKNOWN-* placeholders.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import numpy as np

from app.config import get_settings
from app.cv.association import associate_symbols_and_tags
from app.cv.paddle_recognizer import recognize_crop
from app.models import DetectedSymbol, TextRegion

logger = logging.getLogger(__name__)

# Lazy-loaded singleton — EasyOCR text detector
_reader = None

# P&ID tag patterns:
# - 1 uppercase letter + hyphen + 2-5 digits (+ optional letter), e.g. P-101, V-205A
# - 2-5 uppercase letters + optional hyphen + 2-5 digits (+ optional letter), e.g. PT-101, PMP-101, FIT-100A, LG-10
_TAG_PATTERN = re.compile(
    r"\b([A-Z][-–—]\d{2,5}[A-Z]?|[A-Z]{2,5}[-–—]?\d{2,5}[A-Z]?)\b"
)


def _load_reader():
    """Load EasyOCR reader (lazy singleton, used ONLY for text box detection)."""
    global _reader
    if _reader is not None:
        return _reader

    import easyocr
    _reader = easyocr.Reader(["en"], gpu=False, verbose=False)
    logger.info("EasyOCR text detector initialized")
    return _reader


def normalize_tag(raw: str) -> str:
    """Normalize a raw OCR tag candidate into canonical UPPER-CASE hyphenated form."""
    cleaned = raw.strip().upper()
    cleaned = cleaned.replace("–", "-").replace("—", "-")
    cleaned = re.sub(r"\s*-\s*", "-", cleaned)
    if "-" not in cleaned:
        match = re.match(r"^([A-Z]{2,5})(\d{2,5}[A-Z]?)$", cleaned)
        if match:
            return f"{match.group(1)}-{match.group(2)}"
    return cleaned


def extract_tag_candidate(text: str) -> str:
    """Extract and normalize the first valid P&ID tag from recognized text, or ''."""
    if not text:
        return ""
    upper = text.upper()
    # Collapse spaces around dashes so 'PT - 101' matches cleanly
    upper = re.sub(r"\s*[-–—]\s*", "-", upper)
    match = _TAG_PATTERN.search(upper)
    if not match:
        return ""
    return normalize_tag(match.group(1))


def _collect_pixel_boxes(
    horizontal_list: list,
    free_list: list,
    img_w: int,
    img_h: int,
    padding: int = 3,
) -> list[tuple[int, int, int, int]]:
    """Convert EasyOCR detect() outputs into clamped (x1, y1, x2, y2) pixel boxes."""
    boxes: list[tuple[int, int, int, int]] = []

    for box in horizontal_list or []:
        if len(box) < 4:
            continue
        x_min, x_max, y_min, y_max = box[:4]
        x1 = max(0, int(x_min) - padding)
        y1 = max(0, int(y_min) - padding)
        x2 = min(img_w, int(x_max) + padding)
        y2 = min(img_h, int(y_max) + padding)
        if x2 - x1 >= 5 and y2 - y1 >= 5:
            boxes.append((x1, y1, x2, y2))

    for poly in free_list or []:
        if not poly:
            continue
        xs = [pt[0] for pt in poly]
        ys = [pt[1] for pt in poly]
        x1 = max(0, int(min(xs)) - padding)
        y1 = max(0, int(min(ys)) - padding)
        x2 = min(img_w, int(max(xs)) + padding)
        y2 = min(img_h, int(max(ys)) + padding)
        if x2 - x1 >= 5 and y2 - y1 >= 5:
            boxes.append((x1, y1, x2, y2))

    return boxes


def detect_text_regions(
    image_path: str | Path,
    *,
    min_size: int = 10,
    padding: int = 3,
) -> list[TextRegion]:
    """
    Detect all text bounding boxes on a P&ID image with EasyOCR (`detect`),
    then recognize each crop using PaddleOCR (`recognize_crop`).

    Args:
        image_path: Path to the full-page P&ID image.
        min_size: Minimum text box dimension in pixels passed to EasyOCR detect.
        padding: Pixel margin added around detected text boxes before cropping.

    Returns:
        List of TextRegion objects with normalized coordinates and OCR results.
    """
    from PIL import Image

    img = Image.open(image_path).convert("RGB")
    img_array = np.array(img)
    img_h, img_w = img_array.shape[:2]

    reader = _load_reader()
    try:
        horiz_agg, free_agg = reader.detect(
            img_array,
            min_size=min_size,
            canvas_size=2560,
            reformat=True,
        )
    except Exception as e:
        logger.warning("EasyOCR text detection failed on %s: %s", image_path, e)
        return []

    horizontal_list = horiz_agg[0] if horiz_agg else []
    free_list = free_agg[0] if free_agg else []
    pixel_boxes = _collect_pixel_boxes(
        horizontal_list, free_list, img_w, img_h, padding=padding,
    )

    regions: list[TextRegion] = []
    for x1, y1, x2, y2 in pixel_boxes:
        crop = img_array[y1:y2, x1:x2]
        rec = recognize_crop(crop)
        if not rec.success and rec.error:
            logger.debug("PaddleOCR skipped crop (%d,%d,%d,%d): %s", x1, y1, x2, y2, rec.error)

        raw_text = rec.text.strip()
        normalized = extract_tag_candidate(raw_text)

        regions.append(TextRegion(
            bbox_x=round(x1 / img_w, 6),
            bbox_y=round(y1 / img_h, 6),
            bbox_width=round((x2 - x1) / img_w, 6),
            bbox_height=round((y2 - y1) / img_h, 6),
            pixel_bbox=(x1, y1, x2, y2),
            raw_text=raw_text,
            normalized_tag=normalized,
            is_tag_pattern=bool(normalized),
            det_confidence=1.0,
            ocr_confidence=rec.confidence,
            recognition_engine="paddleocr",
        ))

    logger.info(
        "Text pipeline: %d regions detected by EasyOCR, %d matched tag pattern via PaddleOCR",
        len(regions),
        sum(1 for r in regions if r.is_tag_pattern),
    )
    return regions


def read_tags(
    image_path: str | Path,
    detections: list[DetectedSymbol],
) -> list[DetectedSymbol]:
    """
    Detect + recognize text regions on the image and associate tags with
    detected symbols using spatial candidate ranking.

    Modifies `detections` in-place and returns the list. Does NOT generate
    UNKNOWN-* fallback tags.
    """
    if not detections:
        return detections

    settings = get_settings()
    text_regions = detect_text_regions(image_path)
    associate_symbols_and_tags(
        detections,
        text_regions,
        max_distance=settings.ASSOCIATION_MAX_DISTANCE,
        min_score=settings.ASSOCIATION_MIN_SCORE,
        ambiguity_margin=settings.ASSOCIATION_AMBIGUITY_MARGIN,
    )
    return detections
