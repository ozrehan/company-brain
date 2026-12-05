-- Demo access (v0.9.0) — PostgreSQL prod DDL.
-- SQLite dev gets these columns from SQLAlchemy create_all() in init_db()
-- (plus _ensure_demo_columns() for DBs created before v0.9.0).
-- The live service also adds them at startup via _ensure_demo_columns(),
-- so this file is the durable record, not a deploy step.

ALTER TABLE users ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE workspaces ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS idx_workspaces_is_demo ON workspaces (is_demo, created_at);
