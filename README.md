# Industry Brain

A multi-tenant AI platform for industrial knowledge intelligence — ingests P&ID schematics, OEM manuals, SOPs, regulatory documents, and maintenance logs per plant workspace, and answers technician queries with grounded, cited, hallucination-resistant responses paired with visual component location on the source diagram.

Full architecture, data layer design, and hallucination mitigation strategy: see [`docs/PROJECT.md`](docs/PROJECT.md).

## Repo Structure

```
industry-brain/
├── backend/            FastAPI app
│   └── app/
│       ├── routers/     API endpoints (ingest, query, workspace)
│       ├── services/    business logic
│       ├── rag/         hybrid retrieval + generation orchestration
│       ├── cv/          YOLO inference + OCR association
│       ├── graph/       Neo4j query layer
│       ├── db/          Supabase/pgvector client, schema
│       └── middleware/  workspace_id auth/scoping
├── frontend/            React + Tailwind app
├── ml/
│   ├── training/         YOLOv8 training scripts (Colab-run)
│   ├── inference/        local inference/testing scripts
│   └── dataset_scripts/  label remapping, data.yaml
├── docs/
│   └── PROJECT.md        full architecture & design doc
└── scripts/              ingestion/utility scripts
```

## Setup

### Backend
```bash
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in Supabase, Neo4j, OpenAI credentials
uvicorn app.main:app --reload
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

### ML (YOLO training — run on Colab, not locally)
See `ml/training/README.md` for the Colab notebook flow. Trained weights get copied to Google Drive, then pulled into `backend/app/cv/weights/` for inference.

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React + Tailwind CSS |
| Backend | FastAPI (Python 3.10+) |
| Orchestration | Hand-written (no LangChain/CrewAI) |
| Vector store | Supabase (Postgres + pgvector) |
| Graph store | Neo4j AuraDB |
| Table/layout parsing | LlamaParse |
| OCR | EasyOCR / PaddleOCR |
| Symbol detection | YOLOv8 (custom-trained, 16-class merged taxonomy) |
| Reasoning core | GPT-4o / Gemini 1.5 Pro |
| Embeddings | text-embedding-3-small |

## Status
Hackathon submission — demo video due July 22.
