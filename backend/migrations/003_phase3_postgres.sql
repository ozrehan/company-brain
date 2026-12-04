-- Phase 3 migration (PostgreSQL). SQLite dev gets the same columns via
-- app/database.py _ensure_phase3_columns() and create_all() for new tables.
-- Jobs: persistent background work (in-process worker + Celery share it).
-- Execution records: one verified execution per approval (unique approval_id).
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES workspaces(id),
    kind TEXT NOT NULL,
    ref_id TEXT,
    idempotency_key TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    payload JSONB NOT NULL DEFAULT '{}',
    result JSONB NOT NULL DEFAULT '{}',
    error TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 3,
    next_run_at TIMESTAMPTZ,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    created_by TEXT REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_jobs_tenant_status ON jobs (tenant_id, status);
CREATE INDEX IF NOT EXISTS idx_jobs_idempotency ON jobs (tenant_id, idempotency_key);

CREATE TABLE IF NOT EXISTS execution_records (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES workspaces(id),
    approval_id TEXT UNIQUE,
    task_id TEXT REFERENCES tasks(id),
    action TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'executed',
    delivery TEXT,
    artefact_path TEXT,
    artefact_kind TEXT,
    verified BOOLEAN NOT NULL DEFAULT FALSE,
    detail JSONB NOT NULL DEFAULT '{}',
    executed_by TEXT REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_executions_tenant ON execution_records (tenant_id);

ALTER TABLE tasks ADD COLUMN IF NOT EXISTS needs_info_question TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS blocked_reason TEXT;
ALTER TABLE task_steps ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ;
ALTER TABLE task_steps ADD COLUMN IF NOT EXISTS finished_at TIMESTAMPTZ;
ALTER TABLE task_steps ADD COLUMN IF NOT EXISTS duration_ms INTEGER;
ALTER TABLE task_steps ADD COLUMN IF NOT EXISTS checkpoint JSONB NOT NULL DEFAULT '{}';
