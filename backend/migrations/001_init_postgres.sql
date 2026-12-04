-- Company Brain — 001_init (PostgreSQL production schema)
-- Run: psql "$DATABASE_URL" -f migrations/001_init_postgres.sql
-- Requires: PostgreSQL 15+ and pgvector (CREATE EXTENSION vector).
-- Row-level security: enable RLS per table and add policies keyed on
-- app.current_tenant (set per session by the backend). The application also
-- filters every query by tenant_id; RLS is defence in depth.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  email TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL,
  password_hash TEXT NOT NULL, is_active BOOLEAN DEFAULT TRUE,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS workspaces (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  name TEXT NOT NULL, industry TEXT, description TEXT,
  created_by TEXT REFERENCES users(id) NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS memberships (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  user_id TEXT REFERENCES users(id) NOT NULL,
  workspace_id TEXT REFERENCES workspaces(id) NOT NULL,
  role TEXT NOT NULL DEFAULT 'member',
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (user_id, workspace_id)
);
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  filename TEXT NOT NULL, content_type TEXT, size_bytes INTEGER NOT NULL DEFAULT 0,
  sha256 TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'indexed',
  pii_flagged BOOLEAN DEFAULT FALSE, pii_types JSONB DEFAULT '[]'::jsonb,
  uploaded_by TEXT REFERENCES users(id) NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_documents_tenant ON documents(tenant_id);
CREATE INDEX IF NOT EXISTS idx_documents_sha ON documents(tenant_id, sha256);
CREATE TABLE IF NOT EXISTS chunks (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  document_id TEXT REFERENCES documents(id) ON DELETE CASCADE NOT NULL,
  text TEXT NOT NULL, chunk_index INTEGER NOT NULL DEFAULT 0,
  embedding vector(1536),  -- populated when an embedding provider is configured
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_chunks_tenant ON chunks(tenant_id);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(document_id);
-- Full-text search on chunks (Postgres equivalent of SQLite FTS5):
CREATE INDEX IF NOT EXISTS idx_chunks_fts ON chunks USING gin(to_tsvector('english', text));
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  user_id TEXT REFERENCES users(id) NOT NULL, title TEXT,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE NOT NULL,
  role TEXT NOT NULL, content TEXT NOT NULL, citations JSONB DEFAULT '[]'::jsonb,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  title TEXT NOT NULL, objective TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  idempotency_key TEXT UNIQUE, plan JSONB DEFAULT '[]'::jsonb, result TEXT,
  created_by TEXT REFERENCES users(id) NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS task_steps (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE NOT NULL,
  agent_id TEXT NOT NULL, tool TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  input_data JSONB DEFAULT '{}'::jsonb, output_data JSONB DEFAULT '{}'::jsonb,
  error TEXT, attempts INTEGER DEFAULT 0, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS agent_runs (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  agent_id TEXT NOT NULL, task_id TEXT REFERENCES tasks(id),
  status TEXT NOT NULL DEFAULT 'completed', summary TEXT,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS audit_logs (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT, user_id TEXT, event TEXT NOT NULL,
  detail JSONB DEFAULT '{}'::jsonb, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_audit_tenant ON audit_logs(tenant_id);
-- audit_logs is append-only: revoke UPDATE/DELETE from the app role in prod.
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  task_id TEXT REFERENCES tasks(id), action TEXT NOT NULL,
  payload JSONB DEFAULT '{}'::jsonb, status TEXT NOT NULL DEFAULT 'pending',
  requested_by TEXT REFERENCES users(id) NOT NULL,
  decided_by TEXT REFERENCES users(id), created_at TIMESTAMPTZ DEFAULT now(),
  decided_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS integrations (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  provider TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'disconnected',
  last_sync_at TIMESTAMPTZ, config JSONB DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS model_configs (
  id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
  tenant_id TEXT REFERENCES workspaces(id) NOT NULL,
  provider TEXT NOT NULL DEFAULT 'local', model_name TEXT NOT NULL DEFAULT 'local-extractive',
  task_type TEXT, enabled BOOLEAN DEFAULT TRUE, created_at TIMESTAMPTZ DEFAULT now()
);
-- RLS (defence in depth; enable per table and set app.current_tenant):
-- ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
-- CREATE POLICY tenant_isolation ON documents USING (tenant_id = current_setting('app.current_tenant'));
-- (Repeat for chunks, conversations, messages, tasks, task_steps, agent_runs,
--  approvals, integrations, model_configs, memberships.)
