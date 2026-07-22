RAG Process Plan — Industry Brain
What RAG means here
Your RAG is Hybrid RAG: not just vector search alone. It's vector search (pgvector) + graph traversal (Neo4j) working together, assembled into one context block before the LLM ever sees it. This distinction is the architectural core of your whole project.

The Two Phases
Phase 1 — Ingestion (building the knowledge base)
This is what has to happen before any query can be answered. Think of this as filling the two stores.

Raw Documents
     │
     ├── PDF (OEM Manual, SOP, Factories Act)
     │        │
     │        ├─→ LlamaParse (preserve tables/numbered procedures)
     │        ├─→ Paragraph-aware chunker (never split numbered steps)
     │        ├─→ OpenAI text-embedding-3-small → 1536-dim vector
     │        └─→ INSERT into document_chunks (workspace_id, doc_type, page_number, embedding)
     │
     ├── P&ID Image
     │        │
     │        ├─→ YOLOv8 → bounding boxes (tag, symbol_class, x/y/w/h, confidence)
     │        ├─→ EasyOCR on each crop → asset tag string (e.g. "PMP-101")
     │        └─→ INSERT into assets_registry + MERGE (:Asset) node in Neo4j
     │
     └── Maintenance CSV
              │
              ├─→ Parse rows → INSERT into maintenance_logs
              └─→ MERGE (:FaultEvent) + (Asset)-[:HAD_FAULT]->(FaultEvent) in Neo4j
The critical LLM-assisted step (this is what links Neo4j to the PDF content):

After PDF chunks are in Postgres, an entity extraction pass runs:

For each OEM manual chunk mentioning an asset tag → MERGE (:Procedure) + (Asset)-[:DOCUMENTED_IN]->(Procedure), with document_id + page_number stored on the node as a pointer back to Postgres
For each Factories Act chunk mentioning an asset/activity → MERGE (:RegulatoryRule) + (Asset)-[:GOVERNED_BY]->(RegulatoryRule), same pointer pattern
This is what makes the two stores connected. The graph doesn't store text — it stores pointers to where the text lives in Postgres.

Phase 2 — Query Time (the actual RAG flow)
This is the 8-step orchestration from PROJECT.md Section 7, mapped onto your actual schema:

User Query: "Why is PMP-101 shaking, and can I legally dismantle it?"
                               │
          ┌────────────────────┘
          ▼
  STEP 1: Entity Extraction
          Extract "PMP-101" as the anchor asset tag.
          (Lightweight LLM call or regex — fast, not the expensive call)
          │
          ▼
  STEP 2: Intent Decomposition
          Identify sub-intents: [fault_diagnosis, regulation]
          This decides which graph relationships to traverse and
          whether to force-boost regulatory doc_type in vector search.
          │
          ├──────────────────────────────────────┐
          ▼                                      ▼
  STEP 3: Graph Traversal                STEP 4: Vector Search
  (Neo4j — deterministic)               (Supabase — semantic)
                                        
  MATCH (a:Asset {tag:"PMP-101"})       call match_document_chunks(
  OPTIONAL MATCH (a)-[:HAD_FAULT]->f    query_embedding = embed(query),
  OPTIONAL MATCH (a)-[:GOVERNED_BY]->r  workspace_id = current_workspace,
  OPTIONAL MATCH (a)-[:DOCUMENTED_IN]->p match_count = 5,
  RETURN faults, rules, procedures       similarity_floor = 0.72,
                                        filter_document_type = NULL
  ↓                                     )
  Returns: fault history (dates,        ↓
  descriptions, resolutions)            Returns: top-k chunks from
  + pointer set {document_id,           OEM/SOP/regulatory docs
  page_number} for rules & procedures   (above 0.72 similarity)
          │                                      │
          └──────────────┬───────────────────────┘
                         ▼
  STEP 5: Pointer Resolution
          For each graph node that returned {document_id, page_number},
          fetch the actual chunk text from document_chunks in Postgres.
          (These are the pinpoint retrievals — exact page, not semantic guess)
          │
          ▼
  STEP 6: Safety Boosting (conditional)
          If query contains: "dismantle", "electrical", "pressure",
          "confined space", "lockout", "PPE", "hazard" →
          force-include FACTORIES_ACT document_type chunks regardless
          of their similarity score.
          │
          ▼
  STEP 7: Context Assembly
          Merge all retrieved text into one ordered context block:
          [fault_history_from_graph] + [procedure_text_from_manual]
          + [regulatory_clause_text] + [semantic_chunks]
          Each piece carries: source_file, page_number, doc_type
          │
          ▼
  STEP 8: LLM Call (GPT-4o / Gemini, temp ≤ 0.2)
          System prompt: "Answer ONLY from the context below. 
          For every claim, cite (source, page). If context is 
          insufficient, say I don't know. Never soften safety warnings."
          │
          ▼
  STEP 9: Citation Verification Pass
          Parse each claim + cited (source, page) in the LLM output.
          Confirm that (source, page) exists in the context you sent.
          Compute embedding similarity between the claim and the cited chunk.
          If mismatch → flag or strip before showing to user.
          │
          ▼
  STEP 10: Response Split
           answer_text + citations → chat panel
           Asset(PMP-101).coordinates → assets_registry bbox columns 
                                        → diagram viewer (no LLM involved)
           Log everything to query_logs.
Key Design Decisions Already Made (don't revisit)
Decision	What it means in practice
Graph stores pointers, not text	Procedure.document_id + .page_number in Neo4j point back to document_chunks in Postgres — never copy the text
Vector search has a 0.72 floor	Below this, chunks are dropped rather than included — enables "I don't know" responses
match_document_chunks RPC	Already written in schema.sql — this is your primary vector retrieval call, call it directly from FastAPI
Coordinates bypass the LLM	assets_registry.bbox_x/y/w/h → frontend directly, the model never generates coordinate numbers
Regulatory boost is mandatory	Even if the Factories Act chunk scores below 0.72, safety keywords force its inclusion
The One Tricky Part: LLM-Assisted Entity Extraction During Ingestion
This is the piece that fills the DOCUMENTED_IN and GOVERNED_BY edges in Neo4j. The flow is:

Take a chunk from an OEM manual or Factories Act PDF
Send it to the LLM with a prompt like: "Which asset tags (e.g. PMP-101, CV-42) does this passage mention? What is the one-sentence summary of what it says about each?"
The LLM returns {asset_tag, summary} pairs
For each pair → MERGE the Procedure/RegulatoryRule node, MERGE the relationship to the Asset node, store document_id + page_number as pointers
This is the Neo4j sync step in Day 2 of PLAN.md. It's the most nuanced ingestion step because it relies on LLM output, so you want to MERGE (idempotent), not INSERT — your Cypher schema already handles this correctly.

Summary: Where Each Store Earns Its Keep
Question component	Answered by
Has PMP-101 had faults before?	Neo4j → HAD_FAULT → FaultEvent nodes
What does the manual say about it?	Neo4j pointer → Postgres document_chunks fetch
Can I legally dismantle it?	Neo4j → GOVERNED_BY → RegulatoryRule → pointer → Postgres chunk
What does "dismantling" mean procedurally?	Semantic vector search on document_chunks (SOP/manual)
Where is PMP-101 on the diagram?	assets_registry.bbox_* columns → frontend directly
The LLM only ever sees assembled text from verified sources — it never decides what data to retrieve, only how to synthesize what the retrieval layer already found.