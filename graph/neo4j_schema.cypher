// ============================================================
// INDUSTRY BRAIN — NEO4J SCHEMA
// Run once in Neo4j Browser / AuraDB Query tab (or via driver at setup).
//
// Design principle: graph stores relationships + deterministic
// facts only. Document text, citations, and bounding boxes stay
// in Postgres (document_chunks, documents, assets_registry).
// Graph nodes carry pointer properties (document_id, page_number,
// maintenance_log_id — Postgres UUIDs as strings) back to those
// rows instead of duplicating content.
// ============================================================

// ------------------------------------------------------------
// CONSTRAINTS (each also creates a backing index)
// ------------------------------------------------------------

// Asset: unique per workspace by tag — this is your anchor entity
CREATE CONSTRAINT asset_key IF NOT EXISTS
FOR (a:Asset) REQUIRE (a.workspace_id, a.tag) IS NODE KEY;

CREATE CONSTRAINT fault_event_id IF NOT EXISTS
FOR (f:FaultEvent) REQUIRE f.id IS UNIQUE;

CREATE CONSTRAINT procedure_id IF NOT EXISTS
FOR (p:Procedure) REQUIRE p.id IS UNIQUE;

CREATE CONSTRAINT regulatory_rule_id IF NOT EXISTS
FOR (r:RegulatoryRule) REQUIRE r.id IS UNIQUE;

// ------------------------------------------------------------
// INDEXES — tenant-scoped lookups on non-Asset labels
// (Asset already indexed via its NODE KEY constraint above)
// ------------------------------------------------------------
CREATE INDEX fault_event_workspace     IF NOT EXISTS FOR (f:FaultEvent)     ON (f.workspace_id);
CREATE INDEX procedure_workspace       IF NOT EXISTS FOR (p:Procedure)      ON (p.workspace_id);
CREATE INDEX regulatory_rule_workspace IF NOT EXISTS FOR (r:RegulatoryRule) ON (r.workspace_id);

// ============================================================
// NODE PROPERTY SCHEMA (reference — not executable, for your docs)
// ============================================================
// (:Asset {workspace_id, tag, symbol_class, created_at})
//   symbol_class denormalized from assets_registry.symbol_class — convenience only.
//
// (:FaultEvent {id, workspace_id, event_date, description, resolution,
//                maintenance_log_id, document_id})
//   maintenance_log_id -> Postgres maintenance_logs.id (full row/audit trail)
//
// (:Procedure {id, workspace_id, summary, document_id, page_number})
//   document_id + page_number -> Postgres documents / document_chunks
//
// (:RegulatoryRule {id, workspace_id, clause_ref, summary, document_id, page_number})
//   same pointer pattern as Procedure

// ============================================================
// RELATIONSHIPS (no properties needed for now)
// ============================================================
// (Asset)-[:HAD_FAULT]->(FaultEvent)
// (Asset)-[:DOCUMENTED_IN]->(Procedure)
// (Asset)-[:GOVERNED_BY]->(RegulatoryRule)
// (Procedure)-[:REQUIRES]->(RegulatoryRule)

// ============================================================
// WRITE PATTERNS — reference for your ingestion service
// ============================================================

// 1. From YOLO+OCR detection on a P&ID (after row already written to assets_registry)
// MERGE (a:Asset {workspace_id: $workspace_id, tag: $asset_tag})
// SET a.symbol_class = $symbol_class, a.created_at = coalesce(a.created_at, datetime())

// 2. From a maintenance_logs row
// MATCH (a:Asset {workspace_id: $workspace_id, tag: $asset_tag})
// MERGE (f:FaultEvent {id: $maintenance_log_id})
// SET f.workspace_id = $workspace_id,
//     f.event_date = $event_date,
//     f.description = $description,
//     f.resolution = $resolution,
//     f.maintenance_log_id = $maintenance_log_id,
//     f.document_id = $document_id
// MERGE (a)-[:HAD_FAULT]->(f)

// 3. From OEM manual entity extraction
// MATCH (a:Asset {workspace_id: $workspace_id, tag: $asset_tag})
// MERGE (p:Procedure {id: $procedure_id})
// SET p.workspace_id = $workspace_id,
//     p.summary = $summary,
//     p.document_id = $document_id,
//     p.page_number = $page_number
// MERGE (a)-[:DOCUMENTED_IN]->(p)

// 4. From Factories Act entity extraction
// MATCH (a:Asset {workspace_id: $workspace_id, tag: $asset_tag})
// MERGE (r:RegulatoryRule {id: $rule_id})
// SET r.workspace_id = $workspace_id,
//     r.clause_ref = $clause_ref,
//     r.summary = $summary,
//     r.document_id = $document_id,
//     r.page_number = $page_number
// MERGE (a)-[:GOVERNED_BY]->(r)

// 5. Linking a procedure to the rules it requires (cross-document reasoning)
// MATCH (p:Procedure {id: $procedure_id})
// MATCH (r:RegulatoryRule {id: $rule_id})
// MERGE (p)-[:REQUIRES]->(r)

// ============================================================
// READ PATTERN — the hybrid retrieval traversal at query time
// Example: "Why is PMP-101 shaking, and can I legally dismantle it?"
// ============================================================
// MATCH (a:Asset {workspace_id: $workspace_id, tag: $asset_tag})
// OPTIONAL MATCH (a)-[:HAD_FAULT]->(f:FaultEvent)
// OPTIONAL MATCH (a)-[:GOVERNED_BY]->(r:RegulatoryRule)
// OPTIONAL MATCH (a)-[:DOCUMENTED_IN]->(p:Procedure)
// RETURN a, collect(DISTINCT f) AS faults, collect(DISTINCT r) AS rules, collect(DISTINCT p) AS procedures
//
// Backend then takes the document_id/page_number pointers from faults/rules/procedures
// and fetches the actual text from Postgres (document_chunks) before handing
// everything to the LLM as context.
