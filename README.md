# Industry Brain 🧠⚙️

> **AI for Industrial Knowledge Intelligence** — Unified Asset & Operations Brain

A multi-tenant AI platform that transforms the way industrial plants access their knowledge. Ingest P&ID schematics, OEM manuals, SOPs, regulatory documents, and maintenance logs per plant workspace — then ask any technician question and receive **grounded, cited, hallucination-resistant answers** paired with **visual component location** on the source diagram.

---

## 📋 Table of Contents

- [The Problem](#-the-problem)
- [The Solution](#-the-solution)
- [Live Demo Features](#-live-demo-features)
- [Architecture Overview](#-architecture-overview)
- [RAG Pipeline](#-rag-pipeline)
- [Tech Stack](#-tech-stack)
- [Database Schema](#-database-schema)
- [API Reference](#-api-reference)
- [P&ID CV & OCR Pipeline](#-pid-cv--ocr-pipeline)
- [Project Structure](#-project-structure)
- [Setup & Installation](#-setup--installation)
- [Environment Variables](#-environment-variables)
- [Configuration Tuning](#-configuration-tuning)
- [Contributing](#-contributing)

---

## 🏭 The Problem

A 2024 McKinsey global survey found that professionals in asset-intensive industries spend an average of **35% of their working hours** searching for information, clarifying instructions, or recreating documents that already exist somewhere in the organization.

In India specifically, a NASSCOM-EY study of manufacturing and energy companies found that the average large plant operates across **7–12 disconnected document systems** — P&IDs and engineering drawings in one place, maintenance work orders in another, operating procedures in a third, inspection records in a fourth, and regulatory submissions scattered across email archives.

BIS Research estimated this fragmentation contributes to **18–22% of unplanned downtime events** in Indian heavy industry, as maintenance teams make decisions without access to the right information at the right time.

---

## 💡 The Solution

Industry Brain unifies every document type a plant operator needs into a **single, queryable workspace**:

| Before | After |
|--------|-------|
| Searching 7+ systems manually | One natural-language query |
| "I think it's in the SOP..." | Cited answer with exact page number |
| Can't find valve on a complex P&ID | Visual highlight directly on the diagram |
| Stale tribal knowledge from senior engineers | Real-time retrieval from all source documents |
| No traceability of maintenance history | Full fault history with dates and resolutions |

---

## 🎯 Live Demo Features

### 💬 Chat with Your Plant Documents
Ask questions like a senior engineer who has read every document in the plant:
- *"Valve ERV-6-87 is experiencing heavy vibration. What caused this in the past?"*
- *"What are the regulatory requirements for dismantling an actuator while under pressure?"*
- *"Show me the location of PMP-101 on the P&ID"*

The AI responds with:
- **Structured markdown answers** — headings, bullet points, tables
- **Inline citations** — `[Source: valve_manual.pdf, Page 12]`
- **Flagged claims** — sentences where the source doesn't support the statement are highlighted
- **Confidence score** — overall answer reliability indicator
- **Strict uploaded-file grounding** — generates answers from whichever documents are uploaded (e.g., SOP/OEM/Factories Act even without maintenance logs) and responds with `"This detail is not available in the uploaded files."` when no supporting evidence exists
- **Auto-focused visual diagram highlight** — the queried asset is boxed on the P&ID and the right-hand `DiagramViewer` automatically pans and zooms straight to it (with page switching for multi-page P&ID PDFs)

### 🔍 P&ID Symbol Detection & Tag Association
Upload a P&ID image (Detect page) or P&ID PDF (Documents page, 1 P&ID per workspace) and automatically:
- Detect symbols using **Faster R-CNN ResNet50-FPN-V2** (default) or **YOLOv8**, configurable via `PID_DETECTOR`, mapped into a unified **16-class merged taxonomy**
- Detect candidate text regions across the full drawing via **EasyOCR** (`detect` only) and recognize tag text via **PaddleOCR** (`PP-OCRv4`, recognition-only)
- Link symbols and tags via **spatial candidate-ranking association** (`matched`, `ambiguous`, `unmatched`) without fabricating `UNKNOWN-*` identifiers
- Store raw/ambiguous/unmatched detections in `pid_detections` and verified tagged assets in `assets_registry`
- Persist results per workspace so switching between Chat and Detect keeps your detection overlays and table intact

### 📊 Analytics Dashboard
Track workspace intelligence metrics:
- Total queries, average confidence, response latency breakdown
- Document type distribution (OEM / SOP / P&ID / Regulatory / Maintenance)
- Intent breakdown (fault diagnosis / maintenance / SOP lookup / navigation)
- Top queried assets ranking

### 🕸️ Knowledge Graph Explorer
Interactive force-directed graph showing:
- All detected assets as nodes, color-coded by symbol class
- Relationships as labeled edges (SAME_PID / LOCATED_ON / MAINTAINS / GOVERNED_BY)
- Smart filtering: hide untagged assets, filter by document, toggle symbol classes
- Click any node to see type, confidence, and connections

### 📁 Document Management
- Upload PDFs and CSVs per workspace
- Track processing status through 4 pipeline stages: OCR → Embedding → Graph → CV
- Delete and re-process documents independently

---

## 🏗️ Architecture Overview

```mermaid
graph TB
    subgraph Frontend["Frontend (React + Vite)"]
        UI[Chat UI]
        DV[Diagram Viewer]
        GE[Graph Explorer]
        AN[Analytics]
    end

    subgraph Backend["Backend (FastAPI)"]
        QR[Query Router]
        IR[Ingest Router]
        DR[Detect Router]
        WR[Workspace Router]
        AR[Analytics Router]
        GR[Graph Router]
    end

    subgraph RAG["RAG Pipeline"]
        EE[Entity Extractor]
        VR[Vector Retriever]
        GRt[Graph Retriever]
        CB[Context Builder]
        GN[Generator]
        VF[Citation Verifier]
    end

    subgraph Storage["Storage Layer"]
        SB[(Supabase\nPostgres + pgvector)]
        N4J[(Neo4j AuraDB\nGraph Store)]
        SS[Supabase Storage\nFiles & Images]
    end

    subgraph ML["ML Pipeline"]
        CV[Faster R-CNN / YOLOv8\nSymbol Detection]
        OCR[EasyOCR Detect +\nPaddleOCR Rec]
        ASSOC[Spatial Symbol-Tag\nAssociation]
        EMB[Gemini\nEmbeddings]
    end

    UI --> QR
    QR --> RAG
    RAG --> SB
    RAG --> N4J
    IR --> ML
    ML --> SB
    ML --> N4J
    DR --> CV
    CV --> OCR
    OCR --> ASSOC
    AN --> SB
    GR --> N4J
    GR --> SB
    DV --> SS
```

---

## 🔄 RAG Pipeline

The query pipeline runs 9 deterministic steps — **no LangChain, no CrewAI**, hand-written for full control:

```mermaid
flowchart LR
    Q[User Query] --> EE
    
    EE["1️⃣ Entity Extraction\n(asset tags + intents)"]
    
    EE --> P2
    subgraph P2["2️⃣ Parallel Retrieval"]
        direction TB
        VR[Vector Retriever\npgvector cosine search]
        GRt[Graph Retriever\nNeo4j Cypher]
    end
    
    P2 --> HY["3️⃣ Graph-Pointed\nChunk Hydration"]
    HY --> CB["4️⃣ Context Builder\nRank & deduplicate"]
    CB --> NAV{Navigation\nShort-Circuit?}
    
    NAV -- Yes --> COORD["4.5️⃣ Coordinate Lookup\n(no LLM needed)"]
    NAV -- No --> GN["5️⃣ Generate Answer\nGemini Flash"]
    
    GN --> VF["6️⃣ Citation Verifier\nflag unsupported claims"]
    VF --> AS["7️⃣ Response Assembly"]
    COORD --> AS
    AS --> LOG["8️⃣ Query Logger\n(query_logs)"]
    LOG --> R[Response]
```

### Step Details

| Step | Module | Description |
|------|--------|-------------|
| 1. Entity Extraction | `entity_extractor.py` | Gemini extracts asset tags (e.g., `PMP-101`) and classifies intents (fault, maintenance, SOP, regulation, navigation, general) |
| 2a. Vector Retrieval | `vector_retriever.py` | pgvector cosine similarity search on `document_chunks` with intent-weighted document type boosting |
| 2b. Graph Retrieval | `graph_retriever.py` | Neo4j Cypher queries for asset relationships, fault history from maintenance logs, regulatory links |
| 3. Chunk Hydration | `orchestrator.py` | Fetch full text for chunks referenced by graph relationships |
| 4. Context Building | `context_builder.py` | Deduplicate chunks, rank by relevance, enforce token budget (500 soft / 800 hard) |
| 4.5. Nav Short-Circuit | `orchestrator.py` | If intent=NAVIGATION and bounding box exists: skip LLM entirely, return coordinates deterministically |
| 5. Generation | `generator.py` | Gemini Flash with citation-constrained system prompt — must cite every factual claim |
| 6. Verification | `verifier.py` | Post-generation citation check: flag claims where the cited source doesn't support the statement |
| 7. Assembly | `orchestrator.py` | Merge highlights, citations, flagged claims, and confidence into `QueryResponse` |
| 8. Logging | `orchestrator.py` | Persist query to `query_logs` for analytics (non-blocking — failures don't break responses) |

### Hallucination Mitigation Strategy

1. **Citation-constrained prompting** — system prompt requires `[Source: file, Page N]` for every factual claim
2. **Post-generation verification** — verifier re-checks each citation against the actual source text
3. **Flagged claims display** — unverified citations shown to user as warnings, not hidden
4. **Navigation short-circuit** — bounding box coordinates are deterministic; LLM never guesses a location
5. **Strict uploaded-file grounding** — no external training-knowledge fallback; when uploaded files lack the requested detail, the system responds with `"This detail is not available in the uploaded files."` while still showing any P&ID diagram highlight

---

## 🛠️ Tech Stack

| Layer | Technology | Purpose |
|-------|------------|---------|
| **Frontend** | React 18 + Vite | SPA with hot reload |
| **Styling** | Tailwind CSS + CSS variables | Dark theme, glassmorphism, mesh gradients |
| **State** | Zustand | Global workspace, chat, and persisted detection state |
| **Backend** | FastAPI (Python 3.11) | Async API, auto-generated OpenAPI docs |
| **Orchestration** | Hand-written (no LangChain) | Full control over retrieval order and fallbacks |
| **Vector Store** | Supabase (Postgres + pgvector) | HNSW index for cosine similarity, 3072-dim embeddings |
| **Graph Store** | Neo4j AuraDB | Asset relationships, fault history, regulatory links |
| **File Storage** | Supabase Storage | P&ID page images, PDF storage with public URLs |
| **LLM** | Gemini Flash Lite | Fast, cost-effective generation |
| **Embeddings** | `gemini-embedding-2` (3072-dim) | Semantic search |
| **Symbol Detection** | Faster R-CNN ResNet50-FPN-V2 (default) + YOLOv8 | 32 raw / 16 merged P&ID symbol classes |
| **OCR** | EasyOCR (detection) + PaddleOCR 2.10.0 (`PP-OCRv4`, recognition-only) | Full-page text box detection + cropped tag recognition |
| **Association** | SciPy Hungarian (`linear_sum_assignment`) + geometric scoring | Spatial symbol-to-tag matching (`matched`/`ambiguous`/`unmatched`) |
| **Document Parsing** | PyMuPDF (`pymupdf`) | PDF text chunking and page-by-page P&ID rendering |

---

## 🗄️ Database Schema

The Postgres database (hosted on Supabase) has full Row-Level Security (RLS) — every table is scoped to workspace membership.

```mermaid
erDiagram
    workspaces {
        uuid id PK
        text name
        text industry_type
        uuid created_by FK
        timestamptz created_at
    }
    workspace_members {
        uuid id PK
        uuid workspace_id FK
        uuid user_id FK
        enum role "owner|admin|engineer|viewer"
    }
    documents {
        uuid id PK
        uuid workspace_id FK
        text file_name
        enum document_type "OEM|SOP|PID|FACTORIES_ACT|MAINTENANCE"
        text storage_path
        enum processing_status "pending|processing|completed|failed"
        bool ocr_completed
        bool embedding_completed
        bool graph_completed
        bool cv_completed
    }
    document_chunks {
        uuid id PK
        uuid document_id FK
        text chunk_text
        vector embedding "3072-dim pgvector"
        int page_number
        text source_file
    }
    assets_registry {
        uuid id PK
        uuid workspace_id FK
        uuid document_id FK
        text asset_tag
        text symbol_class
        text raw_class
        text detector_model
        numeric bbox_x
        numeric bbox_y
        numeric bbox_width
        numeric bbox_height
        int page_number
        numeric confidence
        numeric ocr_confidence
        numeric association_score
        text association_status
        text page_image_url
    }
    pid_detections {
        uuid id PK
        uuid workspace_id FK
        uuid document_id FK
        int page_number
        text symbol_class
        text raw_class
        text detector_model
        text asset_tag
        text ocr_text
        numeric ocr_confidence
        numeric association_score
        text association_status
        text page_image_url
    }
    maintenance_logs {
        uuid id PK
        uuid workspace_id FK
        text asset_tag
        date event_date
        text description
        text resolution
        bool synced_to_graph
    }
    chat_sessions {
        uuid id PK
        uuid workspace_id FK
        text title
    }
    chat_messages {
        uuid id PK
        uuid session_id FK
        enum role "user|assistant"
        text message
        numeric confidence_score
        jsonb metadata
    }
    query_logs {
        uuid id PK
        uuid workspace_id FK
        text query_text
        text answer_text
        jsonb citations
        jsonb flagged_claims
        text asset_tag
        enum intent
        numeric response_confidence
        int retrieval_time_ms
        int generation_time_ms
    }

    workspaces ||--o{ workspace_members : "members"
    workspaces ||--o{ documents : "contains"
    documents ||--o{ document_chunks : "chunked into"
    documents ||--o{ assets_registry : "detected in"
    documents ||--o{ pid_detections : "raw detections"
    documents ||--o{ maintenance_logs : "parsed from"
    workspaces ||--o{ chat_sessions : "has"
    chat_sessions ||--o{ chat_messages : "contains"
    workspaces ||--o{ query_logs : "logs"
```

### Key Design Decisions

- **`document_type` denormalized** on `document_chunks` — enables single-query intent-boosted vector search without joins
- **HNSW index** on `document_chunks.embedding` — `vector_cosine_ops`, tuned for sub-10ms retrieval
- **`assets_registry`** stores normalized bbox coordinates (0–1), `page_number`, `page_image_url`, and verified `matched` tags only (never `UNKNOWN-*` placeholders)
- **`pid_detections`** (added in `database/migration_cv_upgrade.sql`) stores **all** CV detections (`matched`, `ambiguous`, and `unmatched`) for Detect UI persistence and inspection
- **`maintenance_logs.synced_to_graph`** flag — tracks which rows have been pushed to Neo4j as fault event nodes
- **`query_logs`** captures full pipeline timing split (retrieval_ms + generation_ms) — feeds analytics dashboard

---

## 📡 API Reference

All endpoints are prefixed with `/api/` via the Vite proxy in development.

### Workspace

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/workspace` | List all workspaces |
| `POST` | `/workspace` | Create a new workspace |
| `GET` | `/workspace/{id}/assets` | List detected assets for a workspace |
| `GET` | `/workspace/{id}/documents` | List documents in workspace |
| `GET` | `/workspace/{id}/chat-sessions` | List chat sessions |
| `POST` | `/workspace/{id}/chat-sessions` | Create a new chat session |
| `GET` | `/workspace/{id}/chat-sessions/{sid}/messages` | Get session message history |
| `PATCH` | `/workspace/{id}/chat-sessions/{sid}` | Update chat session title |
| `DELETE` | `/workspace/{id}/chat-sessions/{sid}` | Delete a chat session |

### Ingest

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/ingest/pdf` | Upload and process a PDF (`OEM`, `SOP`, `FACTORIES_ACT` → chunks+embeddings; `PID` → page-by-page CV pipeline, max 1 P&ID per workspace) |
| `POST` | `/ingest/csv` | Upload a maintenance log CSV |
| `POST` | `/ingest/sync-graph` | Sync Postgres assets, maintenance logs, and extracted entities to Neo4j |

### Query

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/query` | Submit a query (`workspace_id`, `query`, optional `session_id`) through the RAG pipeline |

**Request body:**
```json
{
  "workspace_id": "uuid",
  "query": "What caused the vibration on valve ERV-6-87?",
  "session_id": "uuid"
}
```

**Response:**
```json
{
  "answer": "Based on the maintenance logs... [Source: maintenance_log.csv, Page 1]",
  "citations": [
    { "source_file": "valve_manual.pdf", "page_number": 14, "claim": "..." }
  ],
  "highlights": [
    {
      "document_id": "uuid",
      "asset_tag": "ERV-6-87",
      "symbol_class": "motor_operated_valve",
      "bbox_x": 0.45,
      "bbox_y": 0.32,
      "bbox_width": 0.03,
      "bbox_height": 0.02,
      "page_number": 1,
      "confidence": 0.94,
      "detector_model": "fasterrcnn",
      "association_score": 0.89,
      "image_url": "..."
    }
  ],
  "flagged_claims": [],
  "confidence": 0.91,
  "asset_tags": ["ERV-6-87"],
  "intents": ["fault_diagnosis"],
  "session_id": "uuid"
}
```

### Detect

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/detect/pid` | Run symbol detection + EasyOCR text detect + PaddleOCR recognition + spatial association on an uploaded P&ID image (enforces 1 P&ID per workspace; returns `409` if one already exists) |
| `GET` | `/detect/pid/{workspace_id}` | Fetch the workspace's latest P&ID image and persisted detections (used to keep Detect page state across navigation) |

### Analytics

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/analytics/{workspace_id}/summary` | Aggregated stats: queries, confidence, latency, intent breakdown, top assets |
| `GET` | `/analytics/{workspace_id}/recent` | Last 20 queries with full metadata |

### Graph

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/graph/{workspace_id}/nodes` | All graph nodes (assets) with metadata and document map |

---

## 🎯 P&ID CV & OCR Pipeline

The CV pipeline supports **Faster R-CNN ResNet50-FPN-V2** (default) and **YOLOv8** behind a unified `detect_symbols()` interface sharing one **16-class merged taxonomy** (`backend/app/cv/taxonomy.py`).

### Symbol Classes

| Class | Description | Examples merged from |
|-------|-------------|---------------------|
| `generic_isolation_valve` | All isolation valve types | gate, plug, ball, butterfly, globe, relief, ball_alt |
| `control_valve` | Modulating control valves | control_valve |
| `motor_operated_valve` | Electrically actuated valves | motor_operated_valve |
| `check_valve_alt` | Non-return valves | check_valve, check_valve_alt |
| `needle_valve_alt_a/b` | Fine-control needle valves | needle_valve, needle_valve_alt |
| `orifice_plate` | Flow restriction plates | orifice_plate |
| `field_instrument_bubble` | Instrument circles (PT, FT, etc.) | instrument_bubble_type_a/b/c/d |
| `local_panel_station` | Local control panels | local_panel_station |
| `special_instrument_diamond` | Special instrument symbols | special_instrument_diamond |
| `equipment_tag_box` | Equipment tag rectangles | equipment_tag_box |
| `reducer` | Pipe reducers | reducer |
| `flange_connection` | Flanged joints | flange_connection |
| `strainer` | In-line strainers | strainer |
| `insulated_pipe_section` | Insulated pipe segments | insulated_pipe_section |
| `instrument_tap` | Instrument connections | instrument_tap_a/b/c |

### Detection & OCR Architecture

```
P&ID Image (or rendered PDF page via PyMuPDF)
    │
    ├──► Symbol Detector (PID_DETECTOR = "fasterrcnn" | "yolo")
    │         ├── Faster R-CNN ResNet50-FPN-V2 (fasterrcnn_digitizepid_best.pth, 33 classes, conf ≥ 0.75)
    │         └── YOLOv8 (best.pt, 32 raw classes → 16 merged, conf ≥ 0.25)
    │
    ├──► Full-Page Text Detection (EasyOCR `reader.detect()`, boxes only)
    │         │
    │         └──► Cropped Text Recognition (PaddleOCR 2.10.0 `det=False, rec=True, cls=False`)
    │                   └── Valid P&ID tag regex & normalization (TextRegion list)
    │
    └──► Spatial Candidate-Ranking Association (`association.py`)
              ├── Edge/center distance + containment + alignment + OCR confidence
              ├── Global 1-to-1 assignment (SciPy Hungarian) + ambiguity margin check
              │
              ├──► All detections (`matched` / `ambiguous` / `unmatched`) → `pid_detections`
              └──► Verified `matched` tags only → `assets_registry`
```

### Model & OCR Configuration Details
- **Faster R-CNN**: `fasterrcnn_resnet50_fpn_v2`, checkpoint `backend/app/cv/weights/fasterrcnn_digitizepid_best.pth` (`state_dict`, 33 classes including background), config `backend/app/cv/weights/fasterrcnn_deployment_config.json` (`image_min_size=1200`, `image_max_size=2000`, `confidence_threshold=0.75`, `max_detections_per_image=300`).
- **YOLOv8**: `backend/app/cv/weights/best.pt`, `confidence_threshold=0.25`.
- **OCR Stack** (from `research_artifacts/ocr/OCR2.ipynb`): EasyOCR text-box detector + PaddlePaddle `2.6.2` / PaddleOCR `2.10.0` (`PP-OCRv4` English recognition-only, `use_angle_cls=False`, `use_gpu=False`).
- **Bounding boxes**: Normalized (`0–1` range), top-left origin, resolution-independent.

---

## 📁 Project Structure

```
industry-brain/
├── backend/
│   ├── .env.example              # Environment variable template
│   ├── requirements.txt          # Python dependencies
│   └── app/
│       ├── main.py               # FastAPI app entrypoint, lifespan, routers
│       ├── config.py             # Pydantic settings (env-validated)
│       ├── models.py             # Pydantic request/response models
│       ├── routers/
│       │   ├── workspace.py      # Workspace, sessions, documents CRUD
│       │   ├── ingest.py         # PDF/CSV ingestion trigger
│       │   ├── query.py          # RAG query endpoint
│       │   ├── detect.py         # YOLO detection endpoint
│       │   ├── analytics.py      # Dashboard stats endpoints
│       │   └── graph.py          # Knowledge graph data endpoints
│       ├── rag/
│       │   ├── orchestrator.py   # 9-step query pipeline
│       │   ├── entity_extractor.py  # Asset tag + intent extraction
│       │   ├── vector_retriever.py  # pgvector hybrid search
│       │   ├── graph_retriever.py   # Neo4j asset + fault retrieval
│       │   ├── context_builder.py   # Chunk ranking + token budget
│       │   ├── generator.py         # LLM generation with citation prompt
│       │   ├── verifier.py          # Post-gen citation verification
│       │   └── prompts.py           # All system prompts (centralized)
│       ├── cv/
│       │   ├── taxonomy.py        # Unified 32→16 symbol class mapping
│       │   ├── detector.py        # Configurable dispatcher (Faster R-CNN / YOLO)
│       │   ├── fasterrcnn_detector.py # Faster R-CNN ResNet50-FPN-V2 wrapper
│       │   ├── paddle_recognizer.py   # PaddleOCR PP-OCRv4 recognition-only module
│       │   ├── tag_reader.py      # EasyOCR detect() + PaddleOCR crop recognition
│       │   ├── association.py     # Spatial candidate-ranking symbol–tag matcher
│       │   ├── pipeline.py        # End-to-end CV orchestration & DB persistence
│       │   └── weights/
│       │       ├── fasterrcnn_deployment_config.json
│       │       ├── fasterrcnn_digitizepid_best.pth  # (not in git)
│       │       └── best.pt                          # (not in git)
│       ├── db/
│       │   └── supabase.py       # Supabase client singleton
│       ├── graph/
│       │   └── neo4j_client.py   # Neo4j async driver (lifespan-managed)
│       ├── services/
│       │   ├── ingest_service.py # PDF/CSV/P&ID-PDF processing pipeline
│       │   └── llm.py            # Gemini client wrapper
│       └── middleware/           # Workspace scoping middleware
│   └── tests/                    # Unit & integration tests (unittest)
│
├── frontend/
│   ├── index.html
│   ├── vite.config.js            # Proxy: /api → localhost:8000
│   └── src/
│       ├── App.jsx               # Route definitions
│       ├── main.jsx              # React root
│       ├── index.css             # Global CSS tokens + dark theme
│       ├── api/
│       │   └── client.js         # All API fetch calls
│       ├── store/
│       │   └── useAppStore.js    # Zustand global state
│       ├── components/
│       │   ├── Sidebar.jsx       # Navigation + workspace switcher
│       │   ├── ChatMessage.jsx   # Message bubble + citations + flags
│       │   ├── DiagramViewer.jsx # P&ID image + highlight overlay
│       │   ├── ChatInput.jsx     # Query input with submit
│       │   ├── FileUpload.jsx    # Drag-drop file upload
│       │   ├── CitationChip.jsx  # Inline citation badge
│       │   ├── ConfidenceBadge.jsx # Confidence score indicator
│       │   └── StatusChip.jsx    # Processing status pill
│       └── pages/
│           ├── ChatPage.jsx      # Main Q&A interface + diagram viewer
│           ├── DocumentsPage.jsx # Document upload + management
│           ├── DetectPage.jsx    # P&ID symbol detection tool
│           ├── AnalyticsPage.jsx # Workspace intelligence dashboard
│           ├── GraphPage.jsx     # Interactive knowledge graph explorer
│           └── SettingsPage.jsx  # Workspace settings
│
├── database/
│   ├── schema.sql                       # Full Postgres schema with RLS policies
│   ├── migration_add_chat_metadata.sql  # Chat message metadata JSONB column
│   └── migration_cv_upgrade.sql         # pid_detections table & assets_registry CV columns
│
├── ml/
│   ├── training/                # YOLOv8 training scripts (Colab)
│   ├── inference/               # Local inference/testing scripts
│   └── dataset_scripts/         # Label remapping, data.yaml
│
├── research_artifacts/
│   └── ocr/                     # OCR2.ipynb & benchmark validation CSVs
│
├── docs/
│   └── PROJECT.md               # Full architecture & design document
│
└── demo_data/                   # Sample P&IDs and documents for testing
```

---

## 🚀 Setup & Installation

### Prerequisites

- Python 3.10+
- Node.js 18+
- A [Supabase](https://supabase.com) project with:
  - `pgvector` extension enabled
  - Schema from `database/schema.sql` applied
- A [Neo4j AuraDB](https://neo4j.com/cloud/platform/aura-graph-database/) free instance
- A [Google AI Studio](https://aistudio.google.com) API key (Gemini)

### 1. Clone the repo

```bash
git clone https://github.com/sampatel23/Industry-Brain.git
cd Industry-Brain
```

### 2. Backend Setup

```bash
cd backend

# Create and activate virtual environment
python -m venv venv
# Windows:
.\venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your credentials (see Environment Variables below)

# Run the API server
uvicorn app.main:app --reload
# API docs available at: http://localhost:8000/docs
```

> **Model Weights**: Copy `fasterrcnn_digitizepid_best.pth` (for the default Faster R-CNN detector) and/or `best.pt` (for YOLOv8) into `backend/app/cv/weights/`. Note that `paddlepaddle==2.6.2` requires `numpy==1.26.4` and `opencv-python<4.11` (pinned in `requirements.txt`).

### 3. Database Setup

Apply the schema and migrations to your Supabase project:

1. Open your Supabase project → **SQL Editor**
2. Run `database/schema.sql` (creates core tables, indexes, RLS policies, and `match_document_chunks`)
3. Run `database/migration_add_chat_metadata.sql` (adds `chat_messages.metadata` for persisted citations/highlights)
4. Run `database/migration_cv_upgrade.sql` (adds `pid_detections` table and CV metadata columns on `assets_registry`)

### 4. Frontend Setup

```bash
cd frontend
npm install
npm run dev
# App available at: http://localhost:5173
```

The Vite dev server proxies all `/api/*` requests to `localhost:8000`, so no CORS issues in development.

### 5. ML Training (Optional — Colab)

See `ml/training/README.md` for the Colab notebook workflow. Trained weights are saved to Google Drive, then copied to `backend/app/cv/weights/best.pt` for inference.

---

## 🔑 Environment Variables

Copy `backend/.env.example` to `backend/.env` and fill in:

```env
# Supabase — use the service-role key (bypasses RLS for server-side ops)
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_SERVICE_KEY=eyJ...

# Neo4j AuraDB
NEO4J_URI=neo4j+s://xxxxxxxx.databases.neo4j.io
NEO4J_USER=neo4j
NEO4J_PASSWORD=your-password

# Google Gemini
GEMINI_API_KEY=AIza...

# RAG tuning (optional — these are the defaults)
EMBEDDING_MODEL=models/gemini-embedding-2
LLM_MODEL=gemini-flash-lite-latest
LLM_TEMPERATURE=0.2
SIMILARITY_FLOOR=0.72
VECTOR_MATCH_COUNT=8
# P&ID Computer Vision (optional — these are the defaults)
PID_DETECTOR=fasterrcnn
FRCNN_CONFIDENCE=0.75
YOLO_CONFIDENCE=0.25
```

> ⚠️ **Never commit `.env` to git.** The `.gitignore` already excludes it, but double-check before pushing.

---

## ⚙️ Configuration Tuning

All RAG and Computer Vision parameters can be tuned via environment variables without code changes:

| Variable | Default | Description |
|----------|---------|-------------|
| `EMBEDDING_MODEL` | `models/gemini-embedding-2` | Embedding model (3072-dim) |
| `EMBEDDING_DIMENSIONS` | `3072` | Must match your pgvector column |
| `LLM_MODEL` | `gemini-flash-lite-latest` | Generation model |
| `LLM_TEMPERATURE` | `0.2` | Lower = more deterministic |
| `SIMILARITY_FLOOR` | `0.72` | Minimum cosine similarity to include a chunk |
| `VECTOR_MATCH_COUNT` | `8` | Max chunks returned per vector search |
| `SAFETY_BOOST_MATCH_COUNT` | `4` | Extra regulatory chunks fetched for safety queries |
| `VERIFICATION_SIMILARITY_THRESHOLD` | `0.65` | Citation verification strictness |
| `CHUNK_SOFT_LIMIT` | `500` | Soft token limit per chunk (~chars/4) |
| `CHUNK_HARD_LIMIT` | `800` | Hard cap for chunk truncation |
| `EMBEDDING_BATCH_SIZE` | `50` | Chunks embedded per API batch call |
| `PID_DETECTOR` | `fasterrcnn` | Symbol detector backend (`fasterrcnn` or `yolo`) |
| `FRCNN_CONFIDENCE` | `0.75` | Minimum score for Faster R-CNN detections |
| `YOLO_CONFIDENCE` | `0.25` | Minimum score for YOLOv8 detections |
| `PID_PDF_RENDER_DPI` | `200` | Render DPI for P&ID PDF page rasterization |
| `ASSOCIATION_MAX_DISTANCE` | `3.0` | Max symbol-to-tag gap (in symbol-diagonal units) |
| `ASSOCIATION_MIN_SCORE` | `0.35` | Minimum spatial score to associate a tag |
| `ASSOCIATION_AMBIGUITY_MARGIN` | `0.12` | Score margin below which competing tags are marked `ambiguous` |

---

## 🧪 Running Tests & Builds

```bash
# Backend unit & pipeline tests
cd backend
python -m unittest discover -s tests -v

# Frontend production build check
cd frontend
npm run build
```

---

## 🤝 Contributing

This project was built for the **ET Hackathon 2026** — Theme: Industrial Intelligence / Document Management / Knowledge Engineering.

### Branch Strategy

- `main` — stable, demo-ready code
- `dishank-feature` — feature development branch
- Create feature branches from `dishank-feature`, PR back into it

### What's gitignored (do not push)

```
.env / .env.local / *.env    # Secrets
venv/                         # Python virtual environment
__pycache__/ *.pyc            # Python bytecode
node_modules/                 # Node packages
dist/ build/                  # Build artifacts
*.pt / *.pth                  # ML model weights (large binary)
runs/                         # YOLO training run artifacts
*.zip                         # Archives
*.log                         # Log files
```

---

## 📄 License

Built for the ET Hackathon 2026. All rights reserved.

---

<div align="center">
  <strong>Industry Brain</strong> — Turning disconnected plant documents into actionable industrial intelligence.
</div>
