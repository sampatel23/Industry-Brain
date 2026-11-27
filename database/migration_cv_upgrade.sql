-- ============================================================
-- MIGRATION: CV Pipeline Upgrade (Faster R-CNN + PaddleOCR + Spatial Association)
-- Additive-only migration: preserves existing assets_registry data and schema.
-- ============================================================

-- 1. Extend assets_registry with additive metadata columns
ALTER TABLE assets_registry
    ADD COLUMN IF NOT EXISTS raw_class text,
    ADD COLUMN IF NOT EXISTS detector_model text DEFAULT 'yolo',
    ADD COLUMN IF NOT EXISTS ocr_confidence numeric,
    ADD COLUMN IF NOT EXISTS association_score numeric,
    ADD COLUMN IF NOT EXISTS association_status text,
    ADD COLUMN IF NOT EXISTS page_image_url text;

-- 2. Create pid_detections table to store ALL raw/ambiguous/unmatched detections
--    separately from verified assets_registry entries.
CREATE TABLE IF NOT EXISTS pid_detections (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id       uuid REFERENCES workspaces(id) ON DELETE CASCADE NOT NULL,
    document_id        uuid REFERENCES documents(id) ON DELETE CASCADE NOT NULL,
    page_number        int NOT NULL DEFAULT 1,
    symbol_class       text,
    raw_class          text,
    bbox_x             numeric,
    bbox_y             numeric,
    bbox_width         numeric,
    bbox_height        numeric,
    image_width        int,
    image_height       int,
    confidence         numeric,
    detector_model     text,
    asset_tag          text,
    ocr_text           text,
    ocr_confidence     numeric,
    association_score  numeric,
    association_status text,
    page_image_url     text,
    created_at         timestamptz DEFAULT now(),
    updated_at         timestamptz DEFAULT now()
);

-- 3. Indexes
CREATE INDEX IF NOT EXISTS idx_pid_detections_workspace
    ON pid_detections (workspace_id);
CREATE INDEX IF NOT EXISTS idx_pid_detections_document_page
    ON pid_detections (document_id, page_number);
CREATE INDEX IF NOT EXISTS idx_pid_detections_status
    ON pid_detections (association_status);

-- 4. updated_at trigger (uses set_updated_at() defined in schema.sql)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_pid_detections_updated_at'
    ) THEN
        CREATE TRIGGER trg_pid_detections_updated_at
            BEFORE UPDATE ON pid_detections
            FOR EACH ROW EXECUTE FUNCTION set_updated_at();
    END IF;
END $$;

-- 5. Row Level Security matching schema.sql workspace isolation
ALTER TABLE pid_detections ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE tablename = 'pid_detections' AND policyname = 'select workspace pid_detections'
    ) THEN
        CREATE POLICY "select workspace pid_detections" ON pid_detections
            FOR SELECT USING (is_workspace_member(workspace_id));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE tablename = 'pid_detections' AND policyname = 'insert workspace pid_detections'
    ) THEN
        CREATE POLICY "insert workspace pid_detections" ON pid_detections
            FOR INSERT WITH CHECK (is_workspace_member(workspace_id));
    END IF;
END $$;
