# Unified Asset & Operations Brain
### A multi-tenant AI platform for industrial knowledge intelligence

**Hackathon deadline:** July 22
**Status:** In development

---

## 1. Problem Statement

Industrial operations data is fragmented across 7–12 disconnected silos — P&ID schematics, OEM manuals, maintenance logs, and regulatory frameworks. This costs industrial professionals up to 35% of working hours searching for or duplicating data, and contributes to 18–22% of unplanned downtime. A parallel "knowledge cliff" — 25% of experienced engineers retiring within a decade — threatens to take decades of unwritten operational expertise with them.

**Solution:** A pure-software, multi-tenant platform that ingests a plant's unstructured and structured knowledge (PDFs, CSVs, P&ID images) into a connected knowledge layer, and exposes it through a conversational assistant that answers technician questions with grounded, cited, hallucination-resistant responses — while visually locating the relevant component on the original engineering diagram.

**Example target query:**
> "Why is PMP-101 shaking, and can I legally dismantle it right now?"

**Target response:**
1. Text answer: *"PMP-101 has a chronic history of bearing failure. Check shaft alignment. Per Factories Act Sec 21, you CANNOT dismantle until power is isolated."* — with page citations.
2. Interactive diagram: the source P&ID rendered with a highlighted box around PMP-101.

---

## 2. Scope & Honest Constraints

Given a 15-day build window, this system is designed to work **excellently for one deeply prepared demo workspace**, not generically across arbitrary uploaded plants. This is a deliberate scope decision, not a limitation to hide:

- CV symbol detection is trained on the Digitize-PID benchmark dataset (Paliwal et al., arXiv 2109.03794) and validated on 2–3 specific P&ID diagrams. Generalizing to arbitrary plants' P&ID symbol libraries is future work.
- Some visually near-identical valve subtypes (gate/plug/butterfly bowtie variants) are intentionally collapsed into a coarser `generic_isolation_valve` class rather than shipping false precision — see Section 6.2.
- Instrument tag bubble types (e.g. "GRI", "SDL", "DDL") in the training dataset use synthetic/randomized letter codes, not real ISA S5.1 functional codes. The system identifies these as instrument bubbles by shape; it does not claim to know their specific function beyond what's stated in ingested documents.
- Multi-tenant isolation is real and enforced at the data layer (not just a UI filter) — this is one of the system's genuine differentiators and is not a placeholder.

---

## 3. Architecture Overview

```
Ingestion sources (PDF / CSV / P&ID image)
        ↓
Processing pipeline (OCR, schema mapping, CV symbol detection)
        ↓
Entity + relationship extraction (LLM-assisted NER)
        ↓
Storage layer — tenant-isolated per plant workspace
  ├── Vector store (pgvector)     → unstructured narrative text
  └── Knowledge graph (Neo4j)     → structured facts & relationships
        ↓
Hybrid RAG orchestrator (vector + graph traversal + safety-rule boosting)
        ↓
Field output
  ├── Chat response (citation-constrained, verified)
  └── P&ID viewer (component highlighted via deterministic coordinate lookup)
```

Mobile-optimized. Every layer below the ingestion sources is scoped by `workspace_id` (one workspace = one plant).

---

## 4. Tech Stack

| Layer | Technology | Rationale |
|---|---|---|
| Frontend | React + Tailwind CSS | Full control over polish; team has existing fluency |
| Backend | FastAPI (Python 3.10+) | Async routing, multi-tenant middleware, fast to iterate |
| Orchestration | Hand-written in FastAPI | No LangChain/CrewAI — full control over exactly what enters the prompt, easier to debug hallucination sources, no framework-version risk mid-hackathon |
| Vector store | Supabase (Postgres + pgvector) | RLS gives real multi-tenant enforcement, not just app-level filtering; team has prior experience |
| Graph store | Neo4j AuraDB (free tier) | Matches the "Knowledge Graph" language in the problem spec directly; hosted, no local dependency; built-in visualization for demo |
| Table/layout parsing | LlamaParse | Clean extraction of troubleshooting matrices / torque tables without destroying layout |
| OCR (tag/text reading) | EasyOCR or PaddleOCR | Reads asset tags on P&ID crops; not used for symbol classification |
| Symbol/component detection | YOLOv8 (nano/small), custom-trained | Real object detection on the Digitize-PID dataset (500+ labeled images, merged 32→16 class taxonomy) |
| Reasoning core | GPT-4o or Gemini 1.5 Pro, temperature ≤ 0.2 | Multimodal capability usable as fallback for symbol localization; low temp for factual consistency |
| Embeddings | text-embedding-3-small (OpenAI) | Good quality/cost balance |
| Training environment | Google Colab (T4 GPU, free tier) | Sufficient for YOLOv8n/s on 500 images at 640–960px |

---

## 5. Multi-Tenancy Design

- Every table in Postgres carries a `workspace_id` column; Row Level Security policies enforce that a query can only return rows matching the authenticated user's active workspace.
- Every node in Neo4j carries a `workspace_id` property; every Cypher query in the application layer is parameterized with the authenticated user's workspace — no exceptions. (Neo4j has no built-in RLS equivalent, so this must be enforced consistently in the query layer.)
- Onboarding flow: user creates a workspace ("add your first plant"), lands in an empty workspace, uploads their four document types.
- No cross-workspace data leakage should be demonstrable on request — this is a genuine architectural strength worth calling out explicitly to judges.

---

## 6. Data Layer: What Lives Where

The core storage principle: **the graph stores relationships and deterministic facts (including coordinates); the vector store holds narrative text where meaning matters more than structure.** Where a graph node needs to reference a passage of text (e.g., a regulation clause), it stores a pointer (`source_file`, `page`) into the vector store rather than duplicating the text — this keeps citations traceable to one real place.

### 6.1 Vector Database (pgvector)

| Source | What's embedded |
|---|---|
| OEM manual (PDF) | Chunked paragraphs — descriptions, troubleshooting narrative, warnings |
| SOP file (PDF) | Chunked procedure text, safety notes, prerequisites |
| Factories Act (PDF) | Chunked regulatory clauses |
| Maintenance CSV | Not embedded by default; free-text "notes" columns embedded separately if present |
| P&ID image | Not embedded directly; OCR'd legend/notes text on the drawing is embedded as regular text |

Each chunk's metadata: `workspace_id`, `source_file`, `page_number`, `doc_type` (`manual` / `sop` / `regulatory` / `notes`).

**Chunking rules:**
- Prefer paragraph/section boundaries over fixed token windows.
- Never split inside a numbered procedure (detect via numbered-list pattern; keep whole sequence in one chunk even if oversized).
- Every chunk must carry a page number — this is what makes citations checkable rather than decorative.

**Retrieval:** semantic similarity search (cosine similarity), always filtered by `workspace_id`, optionally boosted toward `doc_type: regulatory` when the query contains safety/legal keywords. Matches below a similarity floor (e.g. 0.72) are dropped rather than force-included — this is what allows the system to say "I don't know" instead of confabulating from weak matches.

### 6.2 Graph Database (Neo4j)

**Node types:**
- `Asset` — one per P&ID-detected component. Properties: `tag` (e.g. `PMP-101`), `symbol_type` (from merged CV taxonomy), `coordinates` (x, y, w, h), `source_diagram`, `workspace_id`
- `FaultEvent` — one per maintenance log row. Properties: `date`, `description`, `resolution`, `workspace_id`
- `Procedure` — lightweight node pointing to OEM manual sections. Properties: `summary`, `source_file`, `page`, `workspace_id`
- `RegulatoryRule` — lightweight node pointing to Factories Act clauses. Properties: `clause_ref`, `source_file`, `page`, `workspace_id`

**Relationships:**
- `(Asset)-[HAD_FAULT]->(FaultEvent)` — from maintenance CSV
- `(Asset)-[DOCUMENTED_IN]->(Procedure)` — from OEM manual
- `(Asset)-[GOVERNED_BY]->(RegulatoryRule)` — from Factories Act
- `(Procedure)-[REQUIRES]->(RegulatoryRule)` — cross-linking compliance prerequisites to procedures

**Retrieval:** graph traversal starting from an anchor entity (asset tag extracted from the query). Deterministic, not similarity-ranked — this is why coordinates and hard facts (did a fault happen, which rule applies) live here rather than in the vector store.

### 6.3 CV Pipeline (P&ID → Graph)

1. YOLOv8 detects symbols on the P&ID image → `(class_id, x, y, w, h, confidence)`
2. Merged taxonomy (32 → 16 classes) collapses visually-confusable bowtie valve variants into `generic_isolation_valve`, and ambiguous instrument bubble subtypes into `field_instrument_bubble` — done after initial training showed these specific classes scoring below mAP50 0.23, confirming the ambiguity was real, not a training artifact.
3. For each detected box, crop the nearby region and run OCR to extract the tag string (e.g. `CV-63264`).
4. Write result as an `Asset` node: `{tag, symbol_type, coordinates, source_diagram, workspace_id}`.
5. Coordinates are never LLM-generated — always pulled directly from this deterministic detection step.

---

## 7. Query Orchestration (Hybrid RAG Flow)

Walking through: *"Why is PMP-101 shaking, and can I legally dismantle it right now?"*

1. **Entity extraction** — identify `PMP-101` as the anchor asset from the query.
2. **Intent decomposition** — lightweight LLM call identifies this as two sub-questions: diagnostic history + compliance/legal check.
3. **Graph lookup (diagnostic)** — `Asset(PMP-101) -[HAD_FAULT]-> FaultEvent`, returns fault history (e.g. recurring bearing failure).
4. **Graph lookup (compliance)** — `Asset(PMP-101) -[GOVERNED_BY]-> RegulatoryRule` and `-[DOCUMENTED_IN]-> Procedure`, returns pointers to the relevant Factories Act clause and SOP/manual section.
5. **Vector fetch** — using pointers from step 4 (or a scoped semantic search if no exact pointer exists), retrieve the actual clause/procedure text with page numbers.
6. **Coordinate lookup** — `Asset(PMP-101).coordinates` and `.source_diagram` read directly from the graph; sent straight to the frontend, bypassing the LLM entirely.
7. **Context bundling** — steps 3–5 merged into one context block, passed to the LLM with the citation-constrained system prompt (Section 8).
8. **Response split** — synthesized text answer (with citations) goes to the chat panel; `(diagram_id, coordinates)` goes to the diagram viewer panel.

---

## 8. Hallucination Mitigation Strategy

Treated as four separate failure points, each with its own guardrail — not solved by prompting alone.

| Failure point | Guardrail |
|---|---|
| Bad retrieval (wrong context fetched) | Similarity floor on vector search; graph traversal is deterministic, not probabilistic |
| Bad chunking (fragmented context) | Paragraph/section-aware chunking; never split numbered procedures; page numbers on every chunk |
| Bad generation (model ignores context) | Citation-constrained system prompt; temperature ≤ 0.2; explicit instruction to refuse rather than guess when context is insufficient; explicit "do not soften safety warnings" rule |
| Bad citation (cites something that doesn't support the claim) | Post-generation verification pass — parse claim + citation, confirm the cited (source, page) exists in retrieved context, and check embedding similarity between claim and cited chunk before trusting it; flagged claims are stripped or marked unverified before display |

**Safety-document boosting:** queries containing safety-relevant keywords (electrical, pressure, confined space, lockout, PPE, hazard) force-include `doc_type: regulatory` chunks regardless of semantic similarity ranking, since technician phrasing often won't closely match legal/regulatory phrasing.

**Evaluation set:** a fixed set of 15–20 test questions across three buckets, checked before demo day:
1. In-scope questions with a known correct answer — verify correctness and citation accuracy.
2. Out-of-scope questions (genuinely absent from ingested docs) — verify the system refuses instead of guessing.
3. Adjacent-but-wrong questions (plausible-sounding, about an asset/procedure not in the dataset) — verify it doesn't pattern-match incorrectly.

This eval set doubles as the demo script.

---

## 9. Frontend / UX

Two-panel layout:
- **Chat panel** — conversational input, synthesized answer with inline citations.
- **Diagram viewer panel** — renders the source P&ID, draws a highlight overlay at the coordinates returned by the graph lookup. Updates when a different cited asset is referenced or clicked (stretch goal; static highlight-on-answer is sufficient for the core demo).

Mobile-optimized responsive layout per the original problem spec.

---

## 10. Build Sequence

| Phase | Focus |
|---|---|
| CV pipeline | Train YOLOv8 on merged 16-class taxonomy; validate mAP50; wire OCR tag association |
| Data layer | Multi-tenant Postgres/pgvector schema with RLS; Neo4j AuraDB schema; ingest one full demo workspace (P&ID, OEM manual, SOP, Factories Act excerpt, maintenance CSV) |
| Orchestration | Hybrid retrieval (vector + graph), citation-constrained generation, verification pass |
| Frontend | Two-panel chat + diagram viewer |
| Integration | End-to-end run of the PMP-101-style query and eval set variations; fix breakages |
| Demo | Record video, rehearse pitch |

---

## 11. Demo Strategy

- Open with the cost of the problem in concrete numbers (35% time lost, 18–22% of downtime), not a stats slide.
- Show one technician query live, end-to-end, no cuts: query typed → hybrid retrieval indicator (graph + vector both visibly considered) → answer with citation → citation click opens source PDF at the right page → diagram highlights the component.
- Include one deliberate "watch it refuse instead of hallucinate" moment on an out-of-scope question — stronger proof of the hallucination-resistance claim than asserting it.
- State architecture trade-offs plainly and briefly (merged valve taxonomy, single validated demo workspace) — judges trust teams more, not less, for naming their own scope decisions before being asked.
- Close on the multi-tenant isolation angle, since it's genuinely implemented and less likely to be matched by competing teams.

---

## Appendix A: CV Symbol Taxonomy (merged, 16 classes)

Source: Digitize-PID dataset (Paliwal et al., arXiv 2109.03794), Figure 3 legend cross-referenced against project's own sample P&ID.

| ID | Class | Confidence note |
|---|---|---|
| 0 | generic_isolation_valve | Merged from 12 confusable bowtie variants (gate/plug/ball/butterfly/globe/relief/needle) |
| 1 | needle_valve_alt_a | High individual mAP, kept separate |
| 2 | needle_valve_alt_b | High individual mAP, kept separate |
| 3 | control_valve | High confidence — distinct dome-actuator shape |
| 4 | orifice_plate | High individual mAP |
| 5 | instrument_tap | Merged from 3 near-identical tap variants |
| 6 | reducer | — |
| 7 | flange_connection | — |
| 8 | strainer | — |
| 9 | insulated_pipe_section | High confidence — matches "INS(°C)" labels in sample P&ID |
| 10 | check_valve_alt | — |
| 11 | motor_operated_valve | High confidence — matches ERV-tagged symbols in sample P&ID |
| 12 | field_instrument_bubble | Merged from 4 tag-prefix variants (GRI/RO/SDL/DDL) — synthetic tag codes, function not inferable |
| 13 | local_panel_station | High confidence (STA) |
| 14 | special_instrument_diamond | Shape confident; tag code (ZLO) synthetic |
| 15 | equipment_tag_box | High confidence — multi-line box (e.g. LG-10) |

---

## Appendix B: Open Items / Next Decisions

- [ ] Confirm final YOLOv8 mAP50 post-merge and post-resolution-bump retrain
- [ ] Decide whether interactive citation-click-updates-highlight is in scope or stretch goal
- [ ] Finalize the 15–20 question eval set and lock the demo script questions from it
- [ ] Confirm Supabase RLS policies tested with two simulated workspaces to prove isolation live if asked
