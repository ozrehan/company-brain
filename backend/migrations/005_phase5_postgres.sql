-- Phase 5 — Company AI Training (full). Postgres prod DDL.
-- SQLite dev gets the same tables/columns via Base.metadata.create_all()
-- + database._ensure_phase5_columns().
CREATE TABLE IF NOT EXISTS training_runs (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES workspaces(id),
    job_id TEXT NOT NULL REFERENCES training_jobs(id),
    run_name TEXT NOT NULL,
    params JSONB NOT NULL DEFAULT '{}'::jsonb,
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'completed',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_training_runs_tenant ON training_runs(tenant_id);
CREATE INDEX IF NOT EXISTS idx_training_runs_job ON training_runs(job_id);

CREATE TABLE IF NOT EXISTS ab_tests (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES workspaces(id),
    job_a_id TEXT NOT NULL REFERENCES training_jobs(id),
    job_b_id TEXT NOT NULL REFERENCES training_jobs(id),
    traffic_split_b DOUBLE PRECISION NOT NULL DEFAULT 0.5,
    status TEXT NOT NULL DEFAULT 'active',
    winner_job_id TEXT,
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_ab_tests_tenant ON ab_tests(tenant_id);

CREATE TABLE IF NOT EXISTS drift_alerts (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES workspaces(id),
    dataset_id TEXT REFERENCES datasets(id),
    job_id TEXT REFERENCES training_jobs(id),
    metric TEXT NOT NULL,
    baseline_value DOUBLE PRECISION,
    current_value DOUBLE PRECISION,
    delta DOUBLE PRECISION,
    detail JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_drift_alerts_tenant ON drift_alerts(tenant_id);

ALTER TABLE datasets ADD COLUMN IF NOT EXISTS retention_days INTEGER;
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS pii_redact BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE dataset_versions ADD COLUMN IF NOT EXISTS quality_report JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE dataset_versions ADD COLUMN IF NOT EXISTS schema JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS f1_score DOUBLE PRECISION;
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS per_label JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS recall_at_k JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS progress DOUBLE PRECISION NOT NULL DEFAULT 0.0;
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS logs JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS deployment_status TEXT NOT NULL DEFAULT 'not_required';
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS deployed_at TIMESTAMPTZ;
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS cloud_provider TEXT;
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS cloud_cost_estimate DOUBLE PRECISION;
