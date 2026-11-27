"""
Faster R-CNN ResNet50-FPN-V2 detector for P&ID symbols.

Loads the trained checkpoint once per process and runs inference,
returning the same DetectedSymbol list as the YOLO detector.

Weights: backend/app/cv/weights/fasterrcnn_digitizepid_best.pth
Config:  backend/app/cv/weights/fasterrcnn_deployment_config.json
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import torch
from PIL import Image
from torchvision import transforms as T

from app.cv.taxonomy import (
    FASTERRCNN_CLASS_NAMES,
    NUM_FASTERRCNN_CLASSES,
    merge_class,
)
from app.models import DetectedSymbol

logger = logging.getLogger(__name__)

_WEIGHTS_DIR = Path(__file__).parent / "weights"
_WEIGHTS_PATH = _WEIGHTS_DIR / "fasterrcnn_digitizepid_best.pth"
_CONFIG_PATH = _WEIGHTS_DIR / "fasterrcnn_deployment_config.json"

# Lazy-loaded singletons
_model = None
_device = None
_config: dict[str, Any] | None = None


def _load_config() -> dict[str, Any]:
    """Load deployment config JSON."""
    global _config
    if _config is not None:
        return _config
    with open(_CONFIG_PATH, "r") as f:
        _config = json.load(f)
    return _config


def _load_model():
    """Load Faster R-CNN model (lazy singleton)."""
    global _model, _device

    if _model is not None:
        return _model, _device

    if not _WEIGHTS_PATH.exists():
        raise FileNotFoundError(
            f"Faster R-CNN weights not found at {_WEIGHTS_PATH}. "
            "Copy fasterrcnn_digitizepid_best.pth into backend/app/cv/weights/"
        )

    config = _load_config()

    # Select device
    _device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    # Build model architecture
    from torchvision.models.detection import fasterrcnn_resnet50_fpn_v2
    from torchvision.models.detection.faster_rcnn import FastRCNNPredictor

    # Read input config
    input_cfg = config.get("input_configuration", {})
    min_size = input_cfg.get("image_min_size", 1200)
    max_size = input_cfg.get("image_max_size", 2000)

    det_cfg = config.get("detection_configuration", {})
    max_dets = det_cfg.get("max_detections_per_image", 300)

    _model = fasterrcnn_resnet50_fpn_v2(
        weights=None,
        num_classes=91,  # COCO default — will be replaced
        min_size=min_size,
        max_size=max_size,
        detections_per_img=max_dets,
    )

    # Replace the classification head for our class count
    in_features = _model.roi_heads.box_predictor.cls_score.in_features
    _model.roi_heads.box_predictor = FastRCNNPredictor(
        in_features, NUM_FASTERRCNN_CLASSES
    )

    # Load checkpoint strictly
    checkpoint = torch.load(
        str(_WEIGHTS_PATH), map_location=_device, weights_only=False,
    )
    state_dict = checkpoint["state_dict"]
    _model.load_state_dict(state_dict, strict=True)
    logger.info(
        "Faster R-CNN loaded strictly (%d keys) on %s",
        len(state_dict), _device,
    )

    _model.to(_device)
    _model.eval()

    return _model, _device


# Image transform — just tensor conversion; GeneralizedRCNNTransform
# inside the model handles resize + normalization.
_to_tensor = T.ToTensor()


def detect_symbols(
    image_path: str | Path,
    *,
    confidence_threshold: float | None = None,
) -> list[DetectedSymbol]:
    """
    Run Faster R-CNN inference on a P&ID diagram image.

    Args:
        image_path: Path to the image file.
        confidence_threshold: Minimum score. Defaults to config value (0.75).

    Returns:
        List of DetectedSymbol with normalized bbox coordinates (0–1 range).
    """
    model, device = _load_model()
    config = _load_config()

    if confidence_threshold is None:
        det_cfg = config.get("detection_configuration", {})
        confidence_threshold = det_cfg.get("confidence_threshold", 0.75)

    # Load image — preserve original dimensions
    img = Image.open(image_path).convert("RGB")
    img_w, img_h = img.size  # PIL gives (width, height)

    tensor = _to_tensor(img).to(device)

    with torch.inference_mode():
        predictions = model([tensor])

    pred = predictions[0]
    boxes = pred["boxes"]     # (N, 4) — x1, y1, x2, y2 in pixel coords
    labels = pred["labels"]   # (N,) — class indices
    scores = pred["scores"]   # (N,) — confidence

    detections: list[DetectedSymbol] = []

    for i in range(len(scores)):
        score = float(scores[i])
        if score < confidence_threshold:
            continue

        label_idx = int(labels[i])
        # Skip background (index 0)
        if label_idx == 0:
            continue

        raw_class = FASTERRCNN_CLASS_NAMES.get(label_idx, f"class_{label_idx}")
        merged_class = merge_class(raw_class)

        x1, y1, x2, y2 = boxes[i].tolist()

        # Normalize to 0–1 range (top-left origin)
        norm_x = x1 / img_w
        norm_y = y1 / img_h
        norm_w = (x2 - x1) / img_w
        norm_h = (y2 - y1) / img_h

        detections.append(DetectedSymbol(
            symbol_class=merged_class,
            raw_class=raw_class,
            confidence=round(score, 4),
            bbox_x=round(norm_x, 6),
            bbox_y=round(norm_y, 6),
            bbox_width=round(norm_w, 6),
            bbox_height=round(norm_h, 6),
            image_width=img_w,
            image_height=img_h,
            detector_model="fasterrcnn",
        ))

    logger.info(
        "Faster R-CNN: %d detections on %s (img %dx%d, threshold=%.2f)",
        len(detections), image_path, img_w, img_h, confidence_threshold,
    )
    return detections
