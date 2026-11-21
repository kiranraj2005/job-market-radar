-- Migration 002: dedupe_key for cross-source and within-source duplicate detection.
-- Safe to run more than once: IF NOT EXISTS guards every statement.
-- Additive only - this MARKS potential duplicates with a shared key, it never
-- deletes a row. The app collapses rows that share a dedupe_key for display;
-- the underlying data (and the ability to undo this) is untouched.

ALTER TABLE jobs ADD COLUMN IF NOT EXISTS dedupe_key TEXT;
CREATE INDEX IF NOT EXISTS idx_jobs_dedupe_key ON jobs (dedupe_key);
