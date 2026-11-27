-- ============================================================
-- MIGRATION: Add content_hash to documents for per-tenant
-- SHA-256 deduplication on upload.
-- Additive-only migration.
-- ============================================================

ALTER TABLE documents
    ADD COLUMN IF NOT EXISTS content_hash text;

CREATE INDEX IF NOT EXISTS idx_documents_workspace_content_hash
    ON documents (workspace_id, content_hash)
    WHERE content_hash IS NOT NULL;
