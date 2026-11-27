"""Tests for Faster R-CNN, YOLO, taxonomy alignment, and PID_DETECTOR switching."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("YOLO_CONFIG_DIR", os.path.join(tempfile.gettempdir(), "ultralytics_cfg"))

from PIL import Image, ImageDraw

from app.config import get_settings
from app.cv.detector import detect_symbols, get_active_detector_name
from app.cv.taxonomy import (
    FASTERRCNN_CLASS_NAMES,
    NUM_FASTERRCNN_CLASSES,
    SYMBOL_TO_DESCRIPTIVE,
    YOLO_CLASS_NAMES,
    merge_class,
)


def _create_synthetic_pid_image(directory: Path) -> Path:
    """Create a synthetic P&ID-like image for detector inference smoke tests."""
    img = Image.new("RGB", (1024, 768), "white")
    draw = ImageDraw.Draw(img)
    draw.line([(80, 300), (920, 300)], fill="black", width=4)
    draw.polygon([(260, 275), (310, 325), (310, 275), (260, 325)], outline="black", width=3)
    draw.ellipse([(520, 140), (620, 240)], outline="black", width=3)
    draw.line([(570, 240), (570, 300)], fill="black", width=3)
    draw.text((545, 180), "PT-101", fill="black")
    draw.text((255, 245), "VLV-205", fill="black")
    path = directory / "synthetic_pid.png"
    img.save(path)
    return path


class TestDetectors(unittest.TestCase):
    def test_taxonomy_mapping_consistency(self):
        self.assertEqual(len(YOLO_CLASS_NAMES), 32)
        self.assertEqual(NUM_FASTERRCNN_CLASSES, 33)
        self.assertEqual(len(FASTERRCNN_CLASS_NAMES), 33)
        self.assertEqual(FASTERRCNN_CLASS_NAMES[0], "background")
        for idx in range(32):
            self.assertEqual(FASTERRCNN_CLASS_NAMES[idx + 1], YOLO_CLASS_NAMES[idx])
            self.assertEqual(SYMBOL_TO_DESCRIPTIVE[f"Symbol_{idx + 1}"], YOLO_CLASS_NAMES[idx])
        self.assertEqual(merge_class("gate_valve"), "generic_isolation_valve")
        self.assertEqual(merge_class("instrument_bubble_type_a"), "field_instrument_bubble")
        self.assertEqual(merge_class("control_valve"), "control_valve")

    def test_detector_selection_via_config(self):
        with patch.dict(os.environ, {"PID_DETECTOR": "yolo"}):
            get_settings.cache_clear()
            try:
                self.assertEqual(get_active_detector_name(), "yolo")
                self.assertEqual(get_active_detector_name("fasterrcnn"), "fasterrcnn")
                with self.assertRaises(ValueError):
                    get_active_detector_name("invalid_model")
            finally:
                get_settings.cache_clear()

    def test_fasterrcnn_strict_load_and_inference(self):
        from app.cv import fasterrcnn_detector

        model, _device = fasterrcnn_detector._load_model()
        self.assertIsNotNone(model)
        self.assertEqual(model.roi_heads.box_predictor.cls_score.out_features, 33)
        self.assertEqual(model.roi_heads.box_predictor.bbox_pred.out_features, 132)

        with tempfile.TemporaryDirectory() as tmp:
            img_path = _create_synthetic_pid_image(Path(tmp))
            detections = detect_symbols(
                img_path,
                detector_name="fasterrcnn",
                confidence_threshold=0.05,
            )
        self.assertIsInstance(detections, list)
        for d in detections:
            self.assertEqual(d.detector_model, "fasterrcnn")
            self.assertTrue(0.0 <= d.bbox_x <= 1.0)
            self.assertTrue(0.0 <= d.bbox_y <= 1.0)
            self.assertTrue(0.0 <= d.bbox_width <= 1.0)
            self.assertTrue(0.0 <= d.bbox_height <= 1.0)
            self.assertEqual(d.image_width, 1024)
            self.assertEqual(d.image_height, 768)
            self.assertIn(d.raw_class, FASTERRCNN_CLASS_NAMES.values())
            self.assertEqual(d.asset_tag, "")

    def test_yolo_load_and_inference(self):
        with tempfile.TemporaryDirectory() as tmp:
            img_path = _create_synthetic_pid_image(Path(tmp))
            detections = detect_symbols(
                img_path,
                detector_name="yolo",
                confidence_threshold=0.05,
            )
        self.assertIsInstance(detections, list)
        for d in detections:
            self.assertEqual(d.detector_model, "yolo")
            self.assertTrue(0.0 <= d.bbox_x <= 1.0)
            self.assertTrue(0.0 <= d.bbox_y <= 1.0)
            self.assertEqual(d.image_width, 1024)
            self.assertEqual(d.image_height, 768)
            self.assertEqual(d.asset_tag, "")


if __name__ == "__main__":
    unittest.main()
