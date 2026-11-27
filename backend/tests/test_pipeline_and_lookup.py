"""Tests for persistence, multi-page P&ID PDF ingestion, multi-drawing lookup, and /detect/pid."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import fitz
from PIL import Image

from app.cv.pipeline import persist_pid_detections
from app.main import app
from app.models import (
    DetectedSymbol,
    DocumentType,
    HighlightCoordinates,
    PIDProcessingResult,
)
from app.rag import graph_retriever, orchestrator
from app.routers import detect as detect_router
from app.services import ingest_service


def _run_coro(coro):
    """Drive an async coroutine without creating a Windows loopback socketpair."""
    try:
        while True:
            coro.send(None)
    except StopIteration as exc:
        return exc.value


class _FakeQuery:
    def __init__(self, table_name: str, store: dict[str, list[dict]]):
        self.table_name = table_name
        self.store = store
        self._filters: list[tuple[str, str, object]] = []
        self._op = "select"
        self._payload = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def upsert(self, payload, **_kwargs):
        self._op = "upsert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col, vals):
        self._filters.append(("in", col, set(vals)))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def execute(self):
        rows = self.store.setdefault(self.table_name, [])
        if self._op in ("insert", "upsert"):
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            rows.extend(items)
            return MagicMock(data=items)
        if self._op == "update":
            matched = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    matched.append(r)
            return MagicMock(data=matched)
        matched = [r for r in rows if self._matches(r)]
        return MagicMock(data=matched)

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            if op == "eq" and row.get(col) != val:
                return False
            if op == "in" and row.get(col) not in val:
                return False
        return True


class _FakeStorageBucket:
    def upload(self, path, _bytes, _opts=None):
        return {"path": path}

    def get_public_url(self, path):
        return f"https://example.supabase.co/storage/v1/object/public/documents/{path}"


class _FakeStorage:
    def get_bucket(self, _name):
        return {"name": _name}

    def create_bucket(self, _name, **_kwargs):
        return {"name": _name}

    def from_(self, _name):
        return _FakeStorageBucket()


class _FakeSupabase:
    def __init__(self):
        self.store: dict[str, list[dict]] = {}
        self.storage = _FakeStorage()

    def table(self, name: str):
        return _FakeQuery(name, self.store)


class TestPipelineAndLookup(unittest.TestCase):
    def test_persist_separates_matched_and_unmatched(self):
        sb = _FakeSupabase()
        dets = [
            DetectedSymbol(
                symbol_class="field_instrument_bubble",
                raw_class="instrument_bubble_type_a",
                confidence=0.95,
                bbox_x=0.1, bbox_y=0.1, bbox_width=0.05, bbox_height=0.05,
                image_width=1000, image_height=800,
                asset_tag="PT-101",
                detector_model="fasterrcnn",
                ocr_text="PT-101",
                ocr_confidence=0.94,
                association_score=0.91,
                association_status="matched",
            ),
            DetectedSymbol(
                symbol_class="generic_isolation_valve",
                raw_class="gate_valve",
                confidence=0.88,
                bbox_x=0.4, bbox_y=0.4, bbox_width=0.05, bbox_height=0.05,
                image_width=1000, image_height=800,
                asset_tag="",
                detector_model="fasterrcnn",
                ocr_text="VLV-205",
                ocr_confidence=0.85,
                association_score=0.55,
                association_status="ambiguous",
            ),
            DetectedSymbol(
                symbol_class="check_valve_alt",
                raw_class="check_valve",
                confidence=0.82,
                bbox_x=0.7, bbox_y=0.7, bbox_width=0.04, bbox_height=0.04,
                image_width=1000, image_height=800,
                asset_tag="",
                detector_model="fasterrcnn",
                association_status="unmatched",
            ),
        ]

        counts = persist_pid_detections(
            sb,
            workspace_id="ws-1",
            document_id="doc-1",
            page_number=2,
            page_image_url="https://example.com/page_2.png",
            detections=dets,
        )
        self.assertEqual(counts["pid_detections_saved"], 3)
        self.assertEqual(counts["assets_registry_saved"], 1)
        self.assertEqual(len(sb.store["pid_detections"]), 3)
        self.assertEqual(len(sb.store["assets_registry"]), 1)
        self.assertEqual(sb.store["assets_registry"][0]["asset_tag"], "PT-101")
        self.assertEqual(sb.store["assets_registry"][0]["detector_model"], "fasterrcnn")
        self.assertEqual(sb.store["assets_registry"][0]["page_number"], 2)

    def test_multipage_pid_pdf_ingestion(self):
        doc = fitz.open()
        for p in (1, 2):
            page = doc.new_page(width=600, height=400)
            page.insert_text((100, 100), f"P&ID Sheet {p} PT-10{p}")
        pdf_bytes = doc.tobytes()
        doc.close()

        sb = _FakeSupabase()
        call_pages = []

        def _fake_cv(_path):
            p = len(call_pages) + 1
            call_pages.append(p)
            det = DetectedSymbol(
                symbol_class="field_instrument_bubble",
                raw_class="instrument_bubble_type_a",
                confidence=0.92,
                bbox_x=0.2, bbox_y=0.2, bbox_width=0.08, bbox_height=0.08,
                image_width=1000, image_height=667,
                asset_tag=f"PT-10{p}",
                detector_model="fasterrcnn",
                ocr_text=f"PT-10{p}",
                ocr_confidence=0.95,
                association_score=0.90,
                association_status="matched",
            )
            return PIDProcessingResult(
                detections=[det],
                matched_count=1,
                ambiguous_count=0,
                unmatched_count=0,
                detector_model="fasterrcnn",
            )

        with (
            patch("app.services.ingest_service.get_supabase", return_value=sb),
            patch("app.services.ingest_service.run_pid_cv_on_image", side_effect=_fake_cv),
        ):
            res = _run_coro(
                ingest_service.ingest_pdf(
                    workspace_id="ws-1",
                    file_name="plant_pid.pdf",
                    file_bytes=pdf_bytes,
                    document_type=DocumentType.PID,
                )
            )

        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["pages"], 2)
        self.assertEqual(res["matched"], 2)
        self.assertEqual(len(sb.store["assets_registry"]), 2)
        self.assertTrue(sb.store["documents"][0]["cv_completed"])
        self.assertEqual(sb.store["documents"][0]["page_count"], 2)
        self.assertEqual(set(sb.store["documents"][0]["metadata"]["page_images"].keys()), {"1", "2"})

    def test_multidrawing_coordinate_lookup_and_page_urls(self):
        sb = _FakeSupabase()
        sb.store["documents"] = [
            {
                "id": "doc-a",
                "storage_path": "https://cdn/doc-a-p1.png",
                "metadata": {"page_images": {"1": "https://cdn/doc-a-p1.png", "2": "https://cdn/doc-a-p2.png"}},
            },
            {
                "id": "doc-b",
                "storage_path": "https://cdn/doc-b-p1.png",
                "metadata": {"page_images": {"1": "https://cdn/doc-b-p1.png"}},
            },
        ]
        sb.store["assets_registry"] = [
            {
                "workspace_id": "ws-1",
                "document_id": "doc-a",
                "asset_tag": "PT-101",
                "symbol_class": "field_instrument_bubble",
                "bbox_x": 0.1, "bbox_y": 0.2, "bbox_width": 0.05, "bbox_height": 0.05,
                "page_number": 2, "image_width": 1200, "image_height": 900,
                "confidence": 0.91, "detector_model": "fasterrcnn",
                "association_score": 0.88, "page_image_url": "https://cdn/doc-a-p2.png",
            },
            {
                "workspace_id": "ws-1",
                "document_id": "doc-b",
                "asset_tag": "PT-101",
                "symbol_class": "field_instrument_bubble",
                "bbox_x": 0.5, "bbox_y": 0.6, "bbox_width": 0.04, "bbox_height": 0.04,
                "page_number": 1, "image_width": 1000, "image_height": 800,
                "confidence": 0.89, "detector_model": "fasterrcnn",
                "association_score": 0.85, "page_image_url": None,
            },
        ]

        with (
            patch("app.rag.graph_retriever.get_supabase", return_value=sb),
            patch("app.rag.orchestrator.get_supabase", return_value=sb),
        ):
            coords = _run_coro(graph_retriever._fetch_asset_coordinates("ws-1", "PT-101"))
            self.assertEqual(len(coords), 2)
            self.assertTrue(all(isinstance(c, HighlightCoordinates) for c in coords))

            responses = orchestrator._build_highlight_responses(coords)
            self.assertEqual(len(responses), 2)
            self.assertEqual(responses[0].page_number, 2)
            self.assertEqual(responses[0].image_url, "https://cdn/doc-a-p2.png")
            self.assertEqual(responses[1].page_number, 1)
            self.assertEqual(responses[1].image_url, "https://cdn/doc-b-p1.png")

    def test_detect_pid_endpoint_contract(self):
        route_paths = set(app.openapi()["paths"].keys())
        self.assertIn("/detect/pid", route_paths)

        buf = io.BytesIO()
        Image.new("RGB", (640, 480), "white").save(buf, format="PNG")
        upload = MagicMock()
        upload.filename = "pid.png"
        upload.content_type = "image/png"
        upload.read = AsyncMock(return_value=buf.getvalue())

        sb = _FakeSupabase()
        fake_result = PIDProcessingResult(
            detections=[
                DetectedSymbol(
                    symbol_class="field_instrument_bubble",
                    raw_class="instrument_bubble_type_a",
                    confidence=0.93,
                    bbox_x=0.1, bbox_y=0.1, bbox_width=0.05, bbox_height=0.05,
                    image_width=640, image_height=480,
                    asset_tag="PT-101",
                    detector_model="fasterrcnn",
                    ocr_text="PT-101",
                    ocr_confidence=0.96,
                    association_score=0.92,
                    association_status="matched",
                ),
                DetectedSymbol(
                    symbol_class="generic_isolation_valve",
                    raw_class="gate_valve",
                    confidence=0.81,
                    bbox_x=0.3, bbox_y=0.3, bbox_width=0.05, bbox_height=0.05,
                    image_width=640, image_height=480,
                    asset_tag="",
                    detector_model="fasterrcnn",
                    association_status="unmatched",
                ),
            ],
            matched_count=1,
            ambiguous_count=0,
            unmatched_count=1,
            detector_model="fasterrcnn",
        )

        with (
            patch("app.routers.detect.run_pid_cv_on_image", return_value=fake_result),
            patch("app.routers.detect.get_supabase", return_value=sb),
        ):
            body = _run_coro(
                detect_router.detect_pid_symbols(
                    workspace_id="ws-1",
                    document_id=None,
                    page_number=1,
                    detector=None,
                    file=upload,
                )
            )

        self.assertEqual(body["count"], 2)
        self.assertEqual(body["matched_count"], 1)
        self.assertEqual(body["unmatched_count"], 1)
        self.assertEqual(body["detector_model"], "fasterrcnn")
        self.assertEqual(len(sb.store["pid_detections"]), 2)
        self.assertEqual(len(sb.store["assets_registry"]), 1)
        self.assertEqual(sb.store["assets_registry"][0]["asset_tag"], "PT-101")

        # Verify GET /detect/pid/{workspace_id} returns persisted detections across navigation
        with patch("app.routers.detect.get_supabase", return_value=sb):
            latest = _run_coro(detect_router.get_latest_pid_detections("ws-1"))
        self.assertEqual(latest["count"], 2)
        self.assertEqual(latest["matched_count"], 1)
        self.assertEqual(latest["unmatched_count"], 1)
        self.assertEqual(latest["detections"][0]["asset_tag"], "PT-101")

        # Verify uploading a second P&ID in the same workspace is rejected with 409
        from fastapi import HTTPException
        buf.seek(0)
        upload2 = MagicMock()
        upload2.filename = "second_pid.png"
        upload2.content_type = "image/png"
        upload2.read = AsyncMock(return_value=buf.getvalue())
        with (
            patch("app.routers.detect.run_pid_cv_on_image", return_value=fake_result),
            patch("app.routers.detect.get_supabase", return_value=sb),
        ):
            with self.assertRaises(HTTPException) as ctx:
                _run_coro(
                    detect_router.detect_pid_symbols(
                        workspace_id="ws-1",
                        document_id=None,
                        page_number=1,
                        detector=None,
                        file=upload2,
                    )
                )
            self.assertEqual(ctx.exception.status_code, 409)

    def test_rag_not_available_when_no_uploaded_docs_match(self):
        from app.models import GraphContext, HighlightCoordinates, Intent, QueryEntities

        entities = QueryEntities(
            asset_tags=["QR-76429"],
            intents=[Intent.MAINTENANCE],
            has_safety_keywords=False,
        )
        graph_ctx = GraphContext(
            highlights=[
                HighlightCoordinates(
                    document_id="doc-pid",
                    asset_tag="QR-76429",
                    bbox_x=0.1, bbox_y=0.2, bbox_width=0.05, bbox_height=0.05,
                    page_number=1, image_width=1000, image_height=800,
                    page_image_url="https://cdn/pid.jpg",
                )
            ]
        )
        sb = _FakeSupabase()

        async def _fake_gather(*aws, **_kwargs):
            return [await a for a in aws]

        with (
            patch("app.rag.orchestrator.asyncio.gather", side_effect=_fake_gather),
            patch("app.rag.entity_extractor.extract_query_entities", new=AsyncMock(return_value=entities)),
            patch("app.rag.graph_retriever.retrieve_graph_context", new=AsyncMock(return_value=graph_ctx)),
            patch("app.rag.vector_retriever.retrieve_vector_context", new=AsyncMock(return_value=[])),
            patch("app.rag.vector_retriever.fetch_chunks_by_reference", new=AsyncMock(return_value=[])),
            patch("app.rag.orchestrator.get_supabase", return_value=sb),
        ):
            res = _run_coro(orchestrator.process_query("ws-1", "what is maintenance procedure for QR-76429?"))

        self.assertIn("This detail is not available in the uploaded files.", res.answer)
        self.assertEqual(len(res.highlights), 1)
        self.assertEqual(res.confidence, 0.0)


if __name__ == "__main__":
    unittest.main()
