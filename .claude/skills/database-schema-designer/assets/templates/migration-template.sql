-- Migration: YYYYMMDDHHMMSS_descriptive_name.sql  (PostgreSQL)
-- Description: [What this migration does]
-- Author: [Your Name]
-- Date: YYYY-MM-DD

-- ============================================================================
-- UP MIGRATION
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '3s'; -- fail the deploy instead of queueing behind a long transaction

-- Step 1: Create table
CREATE TABLE IF NOT EXISTS table_name (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  reference_id bigint      NOT NULL,
  column_name  text        NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now() -- set by the application or a trigger
);

-- Step 2: Add indexes. Plain CREATE INDEX is fine here only because the table is new; on a populated table use
-- CREATE INDEX CONCURRENTLY outside the transaction.
CREATE INDEX idx_table_column ON table_name (column_name);
CREATE INDEX idx_table_reference ON table_name (reference_id);

-- Step 3: Add foreign keys (other_table must exist)
ALTER TABLE table_name
  ADD CONSTRAINT fk_table_reference
  FOREIGN KEY (reference_id) REFERENCES other_table (id)
  ON DELETE CASCADE;

-- Step 4: Data migration (if needed; large backfills run as a separate batched job)
-- UPDATE table_name SET new_column = old_column;

COMMIT;

-- ============================================================================
-- DOWN MIGRATION (destroys the table's data)
-- ============================================================================

-- BEGIN;
-- SET LOCAL lock_timeout = '3s';
-- DROP TABLE IF EXISTS table_name; -- drops its indexes and constraints too
-- COMMIT;

-- ============================================================================
-- VALIDATION
-- ============================================================================

-- Check table exists:
-- SELECT to_regclass('table_name');

-- Check indexes:
-- SELECT indexname FROM pg_indexes WHERE tablename = 'table_name';

-- ============================================================================
-- NOTES
-- ============================================================================
-- Estimated time: [X seconds on Y rows]
-- Requires downtime: [Yes/No]
-- Rollback tested: [Yes/No]
