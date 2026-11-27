"""
PaddleOCR recognition-only module.

Receives already-cropped text images and recognizes text without
running PaddleOCR's own text detector.

Benchmark configuration (from OCR2.ipynb):
  - PaddlePaddle 2.6.2
  - PaddleOCR 2.10.0
  - PP-OCRv4 English recognition model (auto-downloaded)
  - Recognition-only: det=False, rec=True, cls=False
  - CPU inference
  - lang="en"

The model is initialized once per process (lazy singleton).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

_ocr = None


@dataclass
class RecognitionResult:
    """Result from PaddleOCR recognition."""
    text: str
    confidence: float
    success: bool
    error: str | None = None


def _load_ocr():
    """Load PaddleOCR reader (lazy singleton, recognition-only)."""
    global _ocr
    if _ocr is not None:
        return _ocr

    # On Windows, PyTorch must be imported before PaddlePaddle so torch's
    # shm.dll loads cleanly without colliding with Paddle's native DLLs.
    import torch  # noqa: F401
    from paddleocr import PaddleOCR

    _ocr = PaddleOCR(
        use_angle_cls=False,
        lang="en",
        use_gpu=False,
        show_log=False,
    )
    logger.info("PaddleOCR recognition-only reader initialized")
    return _ocr


def recognize_crop(
    crop: np.ndarray | str | Path,
) -> RecognitionResult:
    """
    Recognize text from an already-cropped image region.

    Args:
        crop: Either a numpy array (H, W, C) in RGB or a path to an image file.

    Returns:
        RecognitionResult with text, confidence, and success flag.
    """
    # Validate input
    if isinstance(crop, (str, Path)):
        from PIL import Image
        try:
            img = Image.open(crop).convert("RGB")
            crop_array = np.array(img)
        except Exception as e:
            return RecognitionResult(
                text="", confidence=0.0, success=False,
                error=f"Failed to load image: {e}",
            )
    elif isinstance(crop, np.ndarray):
        # Convert RGB crop array to BGR so numpy input matches cv2.imread channel order
        if crop.ndim == 3 and crop.shape[2] == 3:
            crop_array = crop[:, :, ::-1].copy()
        else:
            crop_array = crop
    else:
        return RecognitionResult(
            text="", confidence=0.0, success=False,
            error=f"Invalid input type: {type(crop)}",
        )

    # Check for empty/tiny crops
    if crop_array.size == 0 or crop_array.shape[0] < 5 or crop_array.shape[1] < 5:
        return RecognitionResult(
            text="", confidence=0.0, success=False,
            error="Crop too small for recognition",
        )

    ocr = _load_ocr()

    try:
        result = ocr.ocr(crop_array, det=False, rec=True, cls=False)

        if not result or not result[0]:
            return RecognitionResult(
                text="", confidence=0.0, success=True,
                error=None,
            )

        # result[0] is a list of (text, confidence) tuples
        texts = []
        confidences = []
        for item in result[0]:
            if item and len(item) >= 2:
                texts.append(str(item[0]))
                confidences.append(float(item[1]))

        if not texts:
            return RecognitionResult(
                text="", confidence=0.0, success=True, error=None,
            )

        combined_text = " ".join(texts)
        avg_confidence = sum(confidences) / len(confidences)

        return RecognitionResult(
            text=combined_text,
            confidence=round(avg_confidence, 4),
            success=True,
        )

    except Exception as e:
        logger.warning("PaddleOCR recognition failed: %s", e)
        return RecognitionResult(
            text="", confidence=0.0, success=False,
            error=str(e),
        )


def recognize_crops(
    crops: list[np.ndarray],
) -> list[RecognitionResult]:
    """
    Batch recognize text from multiple cropped image regions.

    Args:
        crops: List of numpy arrays (H, W, C) in RGB.

    Returns:
        List of RecognitionResult, one per crop.
    """
    return [recognize_crop(c) for c in crops]
