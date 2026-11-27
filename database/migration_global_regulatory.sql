-- ============================================================
-- MIGRATION: Global Shared Regulatory Documents (e.g., Factories Act)
-- Allows government/national acts uploaded once to be queried across
-- every workspace without re-uploading or re-embedding per tenant.
-- Additive-only migration.
-- ============================================================

-- 1. Add is_global flag and allow workspace_id = NULL for global records
ALTER TABLE documents
    ADD COLUMN IF NOT EXISTS is_global boolean DEFAULT false NOT NULL;

ALTER TABLE document_chunks
    ADD COLUMN IF NOT EXISTS is_global boolean DEFAULT false NOT NULL;

ALTER TABLE documents
    ALTER COLUMN workspace_id DROP NOT NULL;

ALTER TABLE document_chunks
    ALTER COLUMN workspace_id DROP NOT NULL;

-- 2. Partial indexes for fast global lookup
CREATE INDEX IF NOT EXISTS idx_documents_global
    ON documents (document_type, processing_status)
    WHERE is_global = true;

CREATE INDEX IF NOT EXISTS idx_document_chunks_global
    ON document_chunks (document_type)
    WHERE is_global = true;

-- 3. Update RLS SELECT policies so workspace members can read global regulatory rows
DROP POLICY IF EXISTS "select workspace documents" ON documents;
CREATE POLICY "select workspace documents" ON documents
    FOR SELECT USING (is_global = true OR is_workspace_member(workspace_id));

DROP POLICY IF EXISTS "select workspace document_chunks" ON document_chunks;
CREATE POLICY "select workspace document_chunks" ON document_chunks
    FOR SELECT USING (is_global = true OR is_workspace_member(workspace_id));

-- 4. Update match_document_chunks RPC to include global regulatory chunks
CREATE OR REPLACE FUNCTION match_document_chunks (
    query_embedding vector(3072),
    match_workspace_id uuid,
    match_count int default 5,
    similarity_floor float default 0.72,
    filter_document_type document_type_enum default null,
    include_global boolean default true
)
RETURNS TABLE (
    id uuid,
    document_id uuid,
    chunk_text text,
    page_number int,
    document_type document_type_enum,
    source_file text,
    similarity float
)
LANGUAGE sql STABLE
AS $$
    SELECT
        document_chunks.id,
        document_chunks.document_id,
        document_chunks.chunk_text,
        document_chunks.page_number,
        document_chunks.document_type,
        document_chunks.source_file,
        1 - (document_chunks.embedding <=> query_embedding) AS similarity
    FROM document_chunks
    WHERE (
        document_chunks.workspace_id = match_workspace_id
        OR (include_global AND document_chunks.is_global = true)
    )
      AND (filter_document_type IS NULL OR document_chunks.document_type = filter_document_type)
      AND 1 - (document_chunks.embedding <=> query_embedding) >= similarity_floor
    ORDER BY document_chunks.embedding <=> query_embedding
    LIMIT match_count;
$$;
