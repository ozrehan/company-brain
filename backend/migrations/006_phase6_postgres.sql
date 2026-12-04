-- Phase 6 — Advanced Autonomy (PostgreSQL prod DDL)
-- SQLite dev gets these tables from SQLAlchemy create_all() in init_db()
-- (tasks.workflow_template / parent_task_id via _ensure_phase6_columns()).

CREATE TABLE IF NOT EXISTS monitors (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES workspaces(id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    config JSONB NOT NULL DEFAULT '{}'::jsonb,
    threshold DOUBLE PRECISION,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    last_run_at TIMESTAMPTZ,
    last_value DOUBLE PRECISION,
    created_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_monitors_tenant ON monitors (tenant_id, enabled);

CREATE TABLE IF NOT EXISTS alerts (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES workspaces(id),
    monitor_id TEXT REFERENCES monitors(id),
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    task_id TEXT REFERENCES tasks(id),
    status TEXT NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_alerts_tenant_status ON alerts (tenant_id, status, created_at DESC);

CREATE TABLE IF NOT EXISTS eval_recommendations (
    id TEXT PRIMARY KEY,
    tenant_id TEXT REFERENCES workspaces(id),
    kind TEXT NOT NULL,
    metric_name TEXT,
    baseline_value DOUBLE PRECISION,
    current_value DOUBLE PRECISION,
    detail TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_eval_recs_tenant ON eval_recommendations (tenant_id, status);

ALTER TABLE tasks ADD COLUMN IF NOT EXISTS workflow_template TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS parent_task_id TEXT REFERENCES tasks(id);
