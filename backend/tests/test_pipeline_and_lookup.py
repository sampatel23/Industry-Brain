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

    def delete(self):
        self._op = "delete"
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
        if self._op == "delete":
            removed = [r for r in rows if self._matches(r)]
            rows[:] = [r for r in rows if not self._matches(r)]
            return MagicMock(data=removed)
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

    def test_strip_latex_math_formats_clean_unicode(self):
        from app.rag.generator import _strip_latex_math

        sample = r"High drop ($\Delta\text{P} > 4.5\text{ bar}$) and vibration ($> 500\text{ Hz}$), cost $100."
        out = _strip_latex_math(sample)
        self.assertEqual(out, "High drop (ΔP > 4.5 bar) and vibration (> 500 Hz), cost $100.")

    def test_sha256_dedup_skips_identical_and_replaces_updated(self):
        import fitz as _fitz
        sb = _FakeSupabase()

        def _make_pdf(text: str) -> bytes:
            d = _fitz.open()
            p = d.new_page()
            p.insert_text((72, 72), text)
            b = d.tobytes()
            d.close()
            return b

        pdf_v1 = _make_pdf("Valve CV-23172 initial manual content page 1.")
        pdf_v2 = _make_pdf("Valve CV-23172 updated manual content revision 2.")
        fake_embed = MagicMock(data=[[0.1] * 8], elapsed_ms=10)

        with (
            patch("app.services.ingest_service.get_supabase", return_value=sb),
            patch("app.services.ingest_service.llm.embed_texts", new=AsyncMock(return_value=fake_embed)),
            patch("app.services.ingest_service.neo4j_client.run_query", new=AsyncMock()),
        ):
            r1 = _run_coro(ingest_service.ingest_pdf("ws-1", "OEM_PID12.pdf", pdf_v1, DocumentType.OEM))
            self.assertEqual(r1["status"], "completed")
            self.assertEqual(len(sb.store["document_chunks"]), 1)
            self.assertEqual(sb.store["document_chunks"][0]["source_file"], "OEM_PID12.pdf")

            # Re-uploading identical bytes must skip without duplicating chunks
            r_dup = _run_coro(ingest_service.ingest_pdf("ws-1", "OEM_PID12_copy.pdf", pdf_v1, DocumentType.OEM))
            self.assertEqual(r_dup["status"], "skipped_duplicate")
            self.assertEqual(len(sb.store["document_chunks"]), 1)

            # Uploading new bytes under the same filename must replace old chunks cleanly
            r_v2 = _run_coro(ingest_service.ingest_pdf("ws-1", "OEM_PID12.pdf", pdf_v2, DocumentType.OEM))
            self.assertEqual(r_v2["status"], "completed")
            self.assertEqual(len(sb.store["document_chunks"]), 1)
            self.assertIn("revision 2", sb.store["document_chunks"][0]["chunk_text"])

    def test_context_builder_never_leaks_uuid_citations_and_extracts_multisource(self):
        from app.models import GraphContext, ProcedureInfo
        from app.rag.context_builder import build_context
        from app.rag.generator import _extract_citations

        ctx = GraphContext(
            procedures=[
                ProcedureInfo(
                    id="p1",
                    summary="Inspect trim kit.",
                    document_id="d47531e8-b374-4c69-bfe7-8a49566eb015",
                    page_number=3,
                    source_file="OEM_PID12.pdf",
                ),
                ProcedureInfo(
                    id="p2",
                    summary="Missing filename node.",
                    document_id="deadbeef-0000-0000-0000-000000000000",
                    page_number=1,
                    source_file=None,
                ),
            ]
        )
        rendered = build_context(ctx, [], [])
        self.assertIn("[Source: OEM_PID12.pdf, Page 3]", rendered)
        self.assertNotIn("d47531e8-b374-4c69-bfe7-8a49566eb015", rendered)
        self.assertNotIn("deadbeef-0000-0000-0000-000000000000", rendered)

        cites = _extract_citations(
            "Vibration limit is 7.1 mm/s RMS [Source: SOP_PID12 (1).pdf, Page 3] [Source: OEM_PID12.pdf, Page 5]."
        )
        self.assertEqual(
            {(c.source_file, c.page_number) for c in cites},
            {("SOP_PID12 (1).pdf", 3), ("OEM_PID12.pdf", 5)},
        )
        for c in cites:
            self.assertIn("7.1 mm/s RMS", c.claim)

    def test_vector_retriever_diversifies_across_documents(self):
        from app.models import VectorChunk
        from app.rag.vector_retriever import _diversify_and_dedup_chunks

        chunks = [
            VectorChunk(id=f"oem-{i}", document_id="doc-oem", chunk_text=f"OEM chunk {i}", page_number=i, document_type="OEM", source_file="OEM.pdf", similarity=0.95 - i * 0.01)
            for i in range(6)
        ] + [
            VectorChunk(id="sop-1", document_id="doc-sop", chunk_text="SOP safety step", page_number=1, document_type="SOP", source_file="SOP.pdf", similarity=0.84),
            VectorChunk(id="act-1", document_id="doc-act", chunk_text="Factories Act Sec 21", page_number=1, document_type="FACTORIES_ACT", source_file="Factories_Act.pdf", similarity=0.82),
        ]
        selected = _diversify_and_dedup_chunks(chunks, limit=6, max_per_document=3)
        sources = {c.source_file for c in selected}
        self.assertEqual(sources, {"OEM.pdf", "SOP.pdf", "Factories_Act.pdf"})

    def test_global_factories_act_shared_across_workspaces_and_reused(self):
        import fitz as _fitz
        from app.routers import workspace as workspace_router

        sb = _FakeSupabase()
        d = _fitz.open()
        p = d.new_page()
        p.insert_text((72, 72), "The Factories Act, 1948 Section 21 and Section 22 safety rules.")
        act_pdf = d.tobytes()
        d.close()

        embed_mock = AsyncMock(return_value=MagicMock(data=[[0.1] * 8], elapsed_ms=12))

        with (
            patch("app.services.ingest_service.get_supabase", return_value=sb),
            patch("app.services.ingest_service.llm.embed_texts", new=embed_mock),
        ):
            r1 = _run_coro(
                ingest_service.ingest_pdf("ws-1", "Factories_Act_1948.pdf", act_pdf, DocumentType.FACTORIES_ACT)
            )
            self.assertEqual(r1["status"], "completed")
            self.assertTrue(r1["is_global"])
            self.assertEqual(embed_mock.call_count, 1)
            self.assertIsNone(sb.store["documents"][0]["workspace_id"])
            self.assertTrue(sb.store["documents"][0]["is_global"])

            # Uploading the same PDF in a brand-new workspace ws-2 must reuse without re-embedding
            r2 = _run_coro(
                ingest_service.ingest_pdf("ws-2", "Factories_Act_1948.pdf", act_pdf, DocumentType.FACTORIES_ACT)
            )
            self.assertEqual(r2["status"], "reused_global")
            self.assertEqual(embed_mock.call_count, 1)

        # Workspace ws-2 document listing sees the shared global Factories Act
        with patch("app.routers.workspace.get_supabase", return_value=sb):
            listed = _run_coro(workspace_router.list_documents("ws-2"))
        self.assertEqual(listed["count"], 1)
        self.assertEqual(listed["documents"][0]["file_name"], "Factories_Act_1948.pdf")
        self.assertTrue(listed["documents"][0]["is_global"])

    def test_fault_events_injected_into_verifier_chunks_and_combined_nav_query(self):
        from app.models import (
            FaultEvent,
            GeneratedAnswer,
            GraphContext,
            HighlightCoordinates,
            Intent,
            QueryEntities,
            VerifiedAnswer,
        )

        entities = QueryEntities(
            asset_tags=["CV-71803"],
            intents=[Intent.NAVIGATION, Intent.FAULT_DIAGNOSIS],
            has_safety_keywords=False,
        )
        graph_ctx = GraphContext(
            faults=[
                FaultEvent(
                    id="fault-1",
                    event_date="2026-01-10",
                    description="Actuator hunting on CV-71803",
                    resolution="Recalibrated positioner",
                    maintenance_log_id="fault-1",
                    document_id="doc-csv",
                    source_file="maintenance_logs.csv",
                )
            ],
            highlights=[
                HighlightCoordinates(
                    document_id="doc-pid",
                    asset_tag="CV-71803",
                    bbox_x=0.2, bbox_y=0.3, bbox_width=0.05, bbox_height=0.05,
                    page_number=1, image_width=1000, image_height=800,
                    page_image_url="https://cdn/pid.jpg",
                )
            ],
        )
        sb = _FakeSupabase()
        gen_mock = AsyncMock(return_value=GeneratedAnswer(answer_text="CV-71803 had actuator hunting.", citations=[]))
        ver_mock = AsyncMock(
            return_value=VerifiedAnswer(
                answer_text="CV-71803 had actuator hunting.",
                verified_citations=[],
                flagged_claims=[],
                confidence_score=1.0,
            )
        )

        async def _fake_gather(*aws, **_kwargs):
            return [await a for a in aws]

        with (
            patch("app.rag.orchestrator.asyncio.gather", side_effect=_fake_gather),
            patch("app.rag.entity_extractor.extract_query_entities", new=AsyncMock(return_value=entities)),
            patch("app.rag.graph_retriever.retrieve_graph_context", new=AsyncMock(return_value=graph_ctx)),
            patch("app.rag.vector_retriever.retrieve_vector_context", new=AsyncMock(return_value=[])),
            patch("app.rag.vector_retriever.fetch_chunks_by_reference", new=AsyncMock(return_value=[])),
            patch("app.rag.generator.generate_answer", new=gen_mock),
            patch("app.rag.verifier.verify_citations", new=ver_mock),
            patch("app.rag.orchestrator.get_supabase", return_value=sb),
        ):
            res = _run_coro(
                orchestrator.process_query("ws-1", "can you locate CV-71803 and tell me if it has any past issue")
            )

        self.assertEqual(res.answer, "CV-71803 had actuator hunting.")
        self.assertEqual(len(res.highlights), 1)
        gen_mock.assert_called_once()
        passed_chunks = ver_mock.call_args.args[1]
        self.assertEqual(len(passed_chunks), 1)
        self.assertEqual(passed_chunks[0].document_type, "MAINTENANCE")
        self.assertEqual(passed_chunks[0].source_file, "maintenance_logs.csv")

    def test_normalize_markdown_tables_splits_collapsed_single_line_table(self):
        from app.rag.generator import _normalize_markdown_tables

        collapsed = (
            "History:\n"
            "| Date | Description | Resolution | | :--- | :--- | :--- | "
            "| 2024-03-14 | Cavitation | Replaced trim | | 2024-11-27 | Hunting | Calibrated |"
        )
        normalized = _normalize_markdown_tables(collapsed)
        expected = (
            "History:\n\n"
            "| Date | Description | Resolution |\n"
            "| :--- | :--- | :--- |\n"
            "| 2024-03-14 | Cavitation | Replaced trim |\n"
            "| 2024-11-27 | Hunting | Calibrated |"
        )
        self.assertEqual(normalized, expected)

        already_multiline = "| A | B |\n| :--- | :--- |\n| 1 | 2 |"
        self.assertEqual(_normalize_markdown_tables(already_multiline), already_multiline)


if __name__ == "__main__":
    unittest.main()
