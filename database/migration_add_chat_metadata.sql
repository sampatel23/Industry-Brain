-- ============================================================
-- MIGRATION: Add metadata column to chat_messages
-- Run this against your Supabase database to support
-- chat history with full message metadata (citations, highlights, etc.)
-- ============================================================

-- Add metadata jsonb column to chat_messages
ALTER TABLE chat_messages
ADD COLUMN IF NOT EXISTS metadata jsonb DEFAULT '{}'::jsonb;

-- Add index for faster metadata queries
CREATE INDEX IF NOT EXISTS idx_chat_messages_metadata
ON chat_messages USING gin (metadata);
