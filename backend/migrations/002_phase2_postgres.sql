-- Company Brain — 002 Phase 2 (PostgreSQL production schema)
-- Run after 001: psql "$DATABASE_URL" -f migrations/002_phase2_postgres.sql
-- Requires pgvector (CREATE EXTENSION vector in 001).
-- SQLite dev equivalent: chunk_embeddings / router_decisions / eval_runs /
-- memory_conflicts / company_profiles tables are created by SQLAlchemy
-- (see app/models.py); vectors are stored as JSON there, pgvector here.

-- 1. Chunk embeddings: 384-d (all-MiniLM-L6-v2) or hashed-TF-IDF 384-d.
--    Production should use MiniLM (or a hosted embedding model) — the
--    model_name column records which backend produced each vector.
CREATE TABLE IF NOT EXISTS chunk_embeddings (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  chunk_id TEXT REFERENCES chunks(id) ON DELETE CASCADE NOT NULL UNIQUE,
  model_name TEXT NOT NULL,
  dim INTEGER NOT NULL DEFAULT 384,
  embedding vector(384),
  vector_json TEXT,  -- kept for parity with SQLite dev storage
  text_hash TEXT NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_tenant ON chunk_embeddings(tenant_id);
-- ANN search in prod (IVFFlat; run ANALYZE after bulk loads):
-- CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_vec
--   ON chunk_embeddings USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- 2. Persisted router decisions (Phase 1 kept them in-memory only).
CREATE TABLE IF NOT EXISTS router_decisions (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT, task_type TEXT NOT NULL, complexity INTEGER DEFAULT 2,
  sensitivity TEXT DEFAULT 'internal', provider TEXT NOT NULL,
  model TEXT NOT NULL, reason TEXT, fallback JSONB DEFAULT '[]'::jsonb,
  est_cost DOUBLE PRECISION DEFAULT 0, est_latency_ms INTEGER DEFAULT 0,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_router_decisions_tenant ON router_decisions(tenant_id);

-- 3. Router evaluation runs.
CREATE TABLE IF NOT EXISTS eval_runs (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT, task_type TEXT NOT NULL, provider TEXT NOT NULL,
  model TEXT NOT NULL, accuracy DOUBLE PRECISION, latency_ms INTEGER,
  est_cost DOUBLE PRECISION, status TEXT NOT NULL DEFAULT 'done',
  detail JSONB DEFAULT '{}'::jsonb, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_eval_runs_tenant ON eval_runs(tenant_id);

-- 4. Memory conflicts (contradictory company knowledge).
CREATE TABLE IF NOT EXISTS memory_conflicts (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  topic TEXT NOT NULL, detail TEXT NOT NULL,
  fact_a_id TEXT, fact_b_id TEXT, source_a TEXT, source_b TEXT,
  resolved BOOLEAN DEFAULT FALSE, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_conflicts_tenant ON memory_conflicts(tenant_id);

-- 5. Company profiles.
CREATE TABLE IF NOT EXISTS company_profiles (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL UNIQUE,
  industry TEXT, mission TEXT,
  products JSONB DEFAULT '[]'::jsonb, departments JSONB DEFAULT '[]'::jsonb,
  goals JSONB DEFAULT '[]'::jsonb, policies JSONB DEFAULT '[]'::jsonb,
  updated_by TEXT REFERENCES users(id),
  updated_at TIMESTAMPTZ DEFAULT now()
);

-- 6. Temporal / conflict columns on memory_facts (new tables get them from
--    SQLAlchemy; existing prod tables need these ALTERs).
ALTER TABLE memory_facts ADD COLUMN IF NOT EXISTS valid_from TIMESTAMPTZ;
ALTER TABLE memory_facts ADD COLUMN IF NOT EXISTS valid_to TIMESTAMPTZ;
ALTER TABLE memory_facts ADD COLUMN IF NOT EXISTS conflict_flag BOOLEAN DEFAULT FALSE;
ALTER TABLE memory_facts ADD COLUMN IF NOT EXISTS conflict_with_id TEXT;
ALTER TABLE entities ADD COLUMN IF NOT EXISTS chunk_id TEXT REFERENCES chunks(id);
ALTER TABLE relationships ADD COLUMN IF NOT EXISTS chunk_id TEXT REFERENCES chunks(id);
ALTER TABLE relationships ADD COLUMN IF NOT EXISTS confidence DOUBLE PRECISION DEFAULT 0.5;

-- RLS (defence in depth; enable per table as in 001):
-- ALTER TABLE chunk_embeddings ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE memory_conflicts ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE company_profiles ENABLE ROW LEVEL SECURITY;
