# PLAN.md — Execution Plan

Read alongside `docs/PROJECT.md`. This file does not redefine architecture, schema, or tech stack — those are already decided in `PROJECT.md`, `backend/app/db/schema.sql`, and `backend/app/graph/neo4j_schema.cypher`. This file is task sequencing only.

**Do not redesign anything below.** Implement against what already exists. If something seems missing, check `PROJECT.md` first before inventing a new approach.

---

## Status as of July 18

- [x] Supabase schema applied (`schema.sql`) — tables, RLS, indexes, `match_document_chunks` RPC
- [x] Neo4j constraints/indexes applied (`neo4j_schema.cypher`)
- [x] Repo scaffolded — `backend/`, `frontend/`, `ml/`, `docs/`
- [ ] YOLOv8 CV model — baseline trained (32-class, mAP50 0.302). Merged 16-class retrain was planned. **Confirm actual current status before doing anything else.**
- [ ] Everything else below is not started

## Time remaining

Today: **July 18**. Deadline: **July 22** (demo video submission). **4 days.**

## Ground rules

- Build for **one fully working demo workspace** (your prepared P&ID, OEM manual, SOP, Factories Act excerpt, maintenance CSV) — not generic multi-plant robustness.
- A working narrow path beats a broad half-built one. Get the PMP-101-style example query working end-to-end before touching anything else.
- If a day runs behind, cut scope using the Cut List below — don't compress every remaining phase equally.

---

## Day 1 — Today (Jul 18): Close the CV loop, start ingestion

1. Confirm YOLO training status first.
   - If the merged-taxonomy retrain isn't finished, finish it now — top priority.
   - Validate mAP50. Save `best.pt` to `backend/app/cv/weights/`.
   - Timebox this to end of day. If accuracy is still weak, accept current state and move on — do not keep retraining past today.
2. Write `ml/inference/` script: load `best.pt` → detect on demo P&ID → crop each detection → EasyOCR the tag → output `(tag, symbol_class, bbox_x, bbox_y, bbox_width, bbox_height, page_number, image_width, image_height, confidence)`.
3. Backend endpoint `POST /ingest/pid`: runs inference, writes to `documents` + `assets_registry`.
4. Test on your real demo P&ID. Confirm rows in `assets_registry` match visible components with sane coordinates.

**Done when:** `assets_registry` has real, correct rows for the demo P&ID.

---

## Day 2 (Jul 19): PDF/CSV ingestion + Neo4j sync

1. PDF ingestion (OEM manual, SOP, Factories Act):
   - Chunk paragraph-aware, preserve page numbers, never split a numbered procedure.
   - Embed each chunk, write to `document_chunks` with correct `document_type`.
   - Update `documents.embedding_completed` / `ocr_completed` flags.
2. CSV ingestion: parse maintenance log → write rows to `maintenance_logs`.
3. Neo4j sync script (Supabase → Neo4j, using the write patterns already documented in `neo4j_schema.cypher`):
   - `assets_registry` rows → `MERGE (:Asset)`
   - `maintenance_logs` rows → `MERGE (:FaultEvent)` + `HAD_FAULT`
   - LLM-assisted extraction from manual/regulatory chunks → `MERGE (:Procedure)` / `(:RegulatoryRule)` + `DOCUMENTED_IN` / `GOVERNED_BY`
4. Run full ingestion once, all 5 files, for the demo workspace.

**Done when:** the demo workspace has real data in every Postgres table and every Neo4j node/relationship type.

---

## Day 3 (Jul 20): RAG orchestration + frontend

1. Query endpoint: extract asset tag → parallel graph traversal (Neo4j) + `match_document_chunks` (Postgres) → context bundling → citation-constrained generation → citation verification pass → split response into `{answer_text, citations}` and `{document_id, bbox}`.
2. Log every query to `query_logs` (intent, timings, asset_tag, etc.).
3. Frontend: two-panel layout — chat panel + P&ID viewer panel that reads `assets_registry` bbox columns for the highlight overlay.
4. Wire frontend to the query endpoint end-to-end.

**Done when:** typing the PMP-101-style question in the UI returns a cited answer AND highlights the component on the diagram.

---

## Day 4 (Jul 21): Test, harden, rehearse

1. Run the 15–20 question eval set (in-scope / out-of-scope / adjacent-but-wrong from `PROJECT.md` Section 8). Fix what breaks.
2. Prove multi-tenant isolation live — two test workspaces, confirm zero cross-contamination in both Postgres and Neo4j.
3. Polish the two-panel UI — this is the demo's first impression.
4. Full timed dry-run of the exact demo script.

**Done when:** the demo script runs clean, twice in a row, no crashes.

---

## Day 5 (Jul 22): Record + submit

1. Record demo video per `PROJECT.md` Section 11 (Demo Strategy).
2. Final review. Submit before deadline.

---

## Cut list — explicitly out of scope, do not build

- Interactive citation-click-updates-highlight (static highlight-on-answer only)
- Onboarding polish beyond a basic "create workspace" flow
- Generalized ingestion for arbitrary/unseen P&ID symbol libraries
- Further YOLO retraining beyond the one merged-taxonomy pass, unless mAP50 is unusably low
- Any UI beyond the two-panel chat + diagram view — no settings pages, no admin dashboards

## Reference files — do not recreate or redesign these

- `docs/PROJECT.md` — architecture, hallucination mitigation strategy, tech stack, demo strategy
- `backend/app/db/schema.sql` — Postgres schema (already applied)
- `backend/app/graph/neo4j_schema.cypher` — Neo4j constraints/indexes (already applied)
- `ml/dataset_scripts/data.yaml` — CV class taxonomy
