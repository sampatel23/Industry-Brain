"""Tests for OCR tag recognition, EasyOCR text detection, and spatial association."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
from PIL import Image, ImageDraw

from app.cv.association import associate_symbols_and_tags
from app.cv.paddle_recognizer import RecognitionResult, recognize_crop
from app.cv.tag_reader import detect_text_regions, extract_tag_candidate, normalize_tag
from app.models import DetectedSymbol, TextRegion


def _sym(
    x: float,
    y: float,
    w: float = 0.06,
    h: float = 0.06,
    cls: str = "field_instrument_bubble",
) -> DetectedSymbol:
    return DetectedSymbol(
        symbol_class=cls,
        raw_class="instrument_bubble_type_a",
        confidence=0.92,
        bbox_x=x,
        bbox_y=y,
        bbox_width=w,
        bbox_height=h,
        image_width=1000,
        image_height=1000,
        detector_model="fasterrcnn",
    )


def _txt(
    x: float,
    y: float,
    tag: str,
    w: float = 0.05,
    h: float = 0.025,
    conf: float = 0.95,
) -> TextRegion:
    return TextRegion(
        bbox_x=x,
        bbox_y=y,
        bbox_width=w,
        bbox_height=h,
        raw_text=tag,
        normalized_tag=normalize_tag(tag) if tag else "",
        is_tag_pattern=bool(extract_tag_candidate(tag)),
        det_confidence=1.0,
        ocr_confidence=conf,
        recognition_engine="paddleocr",
    )


class TestAssociationAndOCR(unittest.TestCase):
    def test_tag_extraction_and_normalization(self):
        self.assertEqual(extract_tag_candidate("PT-101"), "PT-101")
        self.assertEqual(extract_tag_candidate("pt 101"), "")
        self.assertEqual(extract_tag_candidate("PT - 101"), "PT-101")
        self.assertEqual(extract_tag_candidate("PMP101"), "PMP-101")
        self.assertEqual(extract_tag_candidate("FIT-100A"), "FIT-100A")
        self.assertEqual(extract_tag_candidate("P-101"), "P-101")
        self.assertEqual(extract_tag_candidate("FLOW CONTROL"), "")
        self.assertEqual(extract_tag_candidate("UNKNOWN"), "")

    def test_association_matched_contained_and_adjacent(self):
        s1 = _sym(0.20, 0.20, 0.06, 0.06)
        s2 = _sym(0.60, 0.50, 0.05, 0.04, cls="generic_isolation_valve")
        t1 = _txt(0.21, 0.22, "PT-101", w=0.04, h=0.02)
        t2 = _txt(0.60, 0.46, "VLV-205", w=0.05, h=0.02)

        summary = associate_symbols_and_tags([s1, s2], [t1, t2])
        self.assertEqual(summary.matched_indices, [0, 1])
        self.assertEqual(summary.ambiguous_indices, [])
        self.assertEqual(summary.unmatched_indices, [])
        self.assertEqual(s1.asset_tag, "PT-101")
        self.assertEqual(s1.association_status, "matched")
        self.assertEqual(s2.asset_tag, "VLV-205")
        self.assertEqual(s2.association_status, "matched")
        self.assertGreater(s1.association_score, 0.7)

    def test_association_marks_ambiguous_when_competing_tags_close(self):
        s1 = _sym(0.40, 0.40, 0.06, 0.06, cls="generic_isolation_valve")
        t1 = _txt(0.405, 0.34, "VLV-101", w=0.05, h=0.02, conf=0.90)
        t2 = _txt(0.405, 0.48, "VLV-102", w=0.05, h=0.02, conf=0.90)

        summary = associate_symbols_and_tags([s1], [t1, t2], ambiguity_margin=0.12)
        self.assertEqual(summary.matched_indices, [])
        self.assertEqual(summary.ambiguous_indices, [0])
        self.assertEqual(s1.association_status, "ambiguous")
        self.assertEqual(s1.asset_tag, "")

    def test_association_no_fake_unknown_for_unmatched(self):
        s1 = _sym(0.10, 0.10, 0.05, 0.05)
        t_far = _txt(0.85, 0.85, "PT-999", w=0.05, h=0.02)
        t_non_tag = _txt(0.10, 0.10, "INLET", w=0.04, h=0.02)

        summary = associate_symbols_and_tags([s1], [t_far, t_non_tag])
        self.assertEqual(summary.matched_indices, [])
        self.assertEqual(summary.unmatched_indices, [0])
        self.assertEqual(s1.association_status, "unmatched")
        self.assertEqual(s1.asset_tag, "")

    def test_paddle_recognizer_input_validation_and_mocked_ocr(self):
        tiny = np.zeros((2, 2, 3), dtype=np.uint8)
        self.assertFalse(recognize_crop(tiny).success)
        self.assertFalse(recognize_crop(12345).success)  # type: ignore[arg-type]

        crop = np.full((32, 96, 3), 255, dtype=np.uint8)
        mock_reader = MagicMock()
        mock_reader.ocr.return_value = [[("PT-101", 0.985)]]

        with patch("app.cv.paddle_recognizer._load_ocr", return_value=mock_reader):
            res = recognize_crop(crop)

        self.assertTrue(res.success)
        self.assertEqual(res.text, "PT-101")
        self.assertEqual(res.confidence, 0.985)
        mock_reader.ocr.assert_called_once()
        _, kwargs = mock_reader.ocr.call_args
        self.assertEqual(kwargs, {"det": False, "rec": True, "cls": False})

    def test_tag_reader_uses_easyocr_detect_and_paddle_recognize(self):
        with tempfile.TemporaryDirectory() as tmp:
            img = Image.new("RGB", (400, 200), "white")
            draw = ImageDraw.Draw(img)
            draw.text((50, 50), "PT-101", fill="black")
            img_path = Path(tmp) / "tag.png"
            img.save(img_path)

            mock_easyocr = MagicMock()
            mock_easyocr.detect.return_value = ([[[45, 130, 45, 75]]], [[]])

            with (
                patch("app.cv.tag_reader._load_reader", return_value=mock_easyocr),
                patch(
                    "app.cv.tag_reader.recognize_crop",
                    return_value=RecognitionResult(text="PT-101", confidence=0.97, success=True),
                ) as mock_rec,
            ):
                regions = detect_text_regions(img_path)

            mock_easyocr.detect.assert_called_once()
            mock_easyocr.readtext.assert_not_called()
            mock_rec.assert_called_once()
            self.assertEqual(len(regions), 1)
            self.assertEqual(regions[0].normalized_tag, "PT-101")
            self.assertTrue(regions[0].is_tag_pattern)
            self.assertEqual(regions[0].recognition_engine, "paddleocr")

    def test_easyocr_detect_live_runs_without_recognizer(self):
        """Verify EasyOCR text detection runs cleanly (or skips gracefully if weights aren't cached offline)."""
        from app.cv import tag_reader

        with tempfile.TemporaryDirectory() as tmp:
            img = Image.new("RGB", (600, 300), "white")
            draw = ImageDraw.Draw(img)
            draw.text((80, 100), "PT-101", fill="black")
            draw.text((320, 120), "VLV-205", fill="black")
            img_path = Path(tmp) / "pid_text.png"
            img.save(img_path)

            try:
                reader = tag_reader._load_reader()
            except Exception as exc:
                self.skipTest(f"EasyOCR model weights unavailable offline: {exc}")

            horiz, free = reader.detect(str(img_path), min_size=10, canvas_size=1280)
            self.assertIsInstance(horiz, list)
            self.assertIsInstance(free, list)


if __name__ == "__main__":
    unittest.main()
