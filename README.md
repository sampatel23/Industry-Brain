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
- [YOLO Symbol Detection](#-yolo-symbol-detection)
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
- **Visual diagram highlight** — the queried asset is boxed on the actual P&ID image

### 🔍 P&ID Symbol Detection
Upload a P&ID schematic and automatically:
- Detect all symbols using a custom-trained YOLOv8 model (16-class merged taxonomy)
- Extract and associate asset tags via EasyOCR
- Store bounding box coordinates for every detected asset
- Build a spatial index linking equipment tags to diagram positions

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
        YOLO[YOLOv8\nSymbol Detection]
        OCR[EasyOCR\nTag Extraction]
        EMB[Gemini\nEmbeddings]
    end

    UI --> QR
    QR --> RAG
    RAG --> SB
    RAG --> N4J
    IR --> ML
    ML --> SB
    ML --> N4J
    DR --> YOLO
    DR --> OCR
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
5. **External knowledge disclosure** — if context is insufficient, AI explicitly says so with a ⚠️ warning

---

## 🛠️ Tech Stack

| Layer | Technology | Purpose |
|-------|------------|---------|
| **Frontend** | React 18 + Vite | SPA with hot reload |
| **Styling** | Vanilla CSS + CSS variables | Dark theme, glassmorphism, mesh gradients |
| **State** | Zustand | Global workspace/chat state |
| **Backend** | FastAPI (Python 3.10+) | Async API, auto-generated OpenAPI docs |
| **Orchestration** | Hand-written (no LangChain) | Full control over retrieval order and fallbacks |
| **Vector Store** | Supabase (Postgres + pgvector) | HNSW index for cosine similarity, 3072-dim embeddings |
| **Graph Store** | Neo4j AuraDB | Asset relationships, fault history, regulatory links |
| **File Storage** | Supabase Storage | P&ID images, PDF storage with signed URLs |
| **LLM** | Gemini Flash Lite | Fast, cost-effective generation |
| **Embeddings** | `gemini-embedding-2` (3072-dim) | Semantic search |
| **Symbol Detection** | YOLOv8 (custom-trained) | 16-class P&ID symbol taxonomy |
| **OCR** | EasyOCR | Asset tag extraction from P&ID images |
| **Document Parsing** | PyMuPDF | PDF text extraction and page rendering |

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
        numeric bbox_x
        numeric bbox_y
        numeric bbox_width
        numeric bbox_height
        numeric confidence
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
    documents ||--o{ maintenance_logs : "parsed from"
    workspaces ||--o{ chat_sessions : "has"
    chat_sessions ||--o{ chat_messages : "contains"
    workspaces ||--o{ query_logs : "logs"
```

### Key Design Decisions

- **`document_type` denormalized** on `document_chunks` — enables single-query intent-boosted vector search without joins
- **HNSW index** on `document_chunks.embedding` — `vector_cosine_ops`, tuned for sub-10ms retrieval
- **`assets_registry`** stores normalized bbox coordinates (0–1) — resolution-independent, works at any zoom
- **`maintenance_logs.synced_to_graph`** flag — tracks which rows have been pushed to Neo4j as fault event nodes
- **`query_logs`** captures full pipeline timing split (retrieval_ms + generation_ms) — feeds analytics dashboard

---

## 📡 API Reference

All endpoints are prefixed with `/api/` via the Vite proxy in development.

### Workspace

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/workspace/` | List all workspaces for authenticated user |
| `POST` | `/workspace/` | Create a new workspace |
| `GET` | `/workspace/{id}/documents` | List documents in workspace |
| `GET` | `/workspace/{id}/sessions` | List chat sessions |
| `POST` | `/workspace/{id}/sessions` | Create a new chat session |
| `GET` | `/workspace/{id}/sessions/{sid}/messages` | Get session message history |
| `DELETE` | `/workspace/{id}/sessions/{sid}` | Delete a chat session |

### Ingest

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/ingest/{workspace_id}/pdf` | Upload and process a PDF document |
| `POST` | `/ingest/{workspace_id}/csv` | Upload a maintenance log CSV |

### Query

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/query/{workspace_id}` | Submit a query through the full RAG pipeline |

**Request body:**
```json
{
  "query": "What caused the vibration on valve ERV-6-87?",
  "session_id": "uuid",
  "user_id": "uuid"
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
    { "asset_tag": "ERV-6-87", "bbox_x": 0.45, "bbox_y": 0.32, "bbox_width": 0.03, "bbox_height": 0.02, "image_url": "..." }
  ],
  "flagged_claims": [],
  "confidence": 0.91,
  "asset_tags": ["ERV-6-87"],
  "intents": ["fault_diagnosis"]
}
```

### Detect

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/detect/{workspace_id}/pid` | Run YOLO + OCR on an uploaded P&ID image |
| `GET` | `/detect/{workspace_id}/assets` | List all detected assets with bounding boxes |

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

## 🎯 YOLO Symbol Detection

The CV pipeline uses a custom-trained **YOLOv8** model for P&ID symbol detection with a **16-class merged taxonomy**.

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

### Detection Pipeline

```
P&ID Image
    │
    ├──► YOLOv8 Inference (best.pt)
    │         │
    │         └── DetectedSymbol list
    │              (class, bbox, confidence)
    │
    ├──► EasyOCR Text Extraction
    │         │
    │         └── Text regions with coordinates
    │
    └──► Spatial Association
              │
              └── Match text nearest to each bounding box
                       │
                       └── assets_registry rows
                            (asset_tag + bbox + symbol_class)
```

### Training Details
- Architecture: YOLOv8 (Ultralytics)
- Training: Google Colab (GPU)
- Weights location: `backend/app/cv/weights/best.pt`
- Minimum confidence threshold: 0.25
- Bounding boxes: normalized (0–1 range), top-left origin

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
│       │   ├── detector.py       # YOLOv8 inference wrapper (singleton)
│       │   ├── tag_reader.py     # EasyOCR text extraction + association
│       │   └── weights/
│       │       └── best.pt       # Trained YOLO weights (not in git)
│       ├── db/
│       │   └── supabase.py       # Supabase client singleton
│       ├── graph/
│       │   └── neo4j_client.py   # Neo4j async driver (lifespan-managed)
│       ├── services/
│       │   ├── ingest_service.py # Full document processing pipeline
│       │   └── llm.py            # Gemini client wrapper
│       └── middleware/           # Workspace scoping middleware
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
│   └── schema.sql               # Full Postgres schema with RLS policies
│
├── ml/
│   ├── training/                # YOLOv8 training scripts (Colab)
│   ├── inference/               # Local inference/testing scripts
│   └── dataset_scripts/         # Label remapping, data.yaml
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

> **YOLO Weights**: Copy your trained `best.pt` into `backend/app/cv/weights/best.pt`. Without this file, the `/detect` endpoints will return a 500 error.

### 3. Database Setup

Apply the schema to your Supabase project:

1. Open your Supabase project → **SQL Editor**
2. Paste and run the contents of `database/schema.sql`
3. This creates all tables, indexes, RLS policies, and the `match_document_chunks` RPC function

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
```

> ⚠️ **Never commit `.env` to git.** The `.gitignore` already excludes it, but double-check before pushing.

---

## ⚙️ Configuration Tuning

All RAG parameters can be tuned via environment variables without code changes:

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
