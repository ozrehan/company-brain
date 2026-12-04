-- Phase 4 — Enterprise Integrations (PostgreSQL prod DDL)
-- SQLite dev gets these tables from SQLAlchemy create_all() in init_db().
-- Sync state itself lives in integrations.config (JSONB) + these log tables.

CREATE TABLE IF NOT EXISTS integration_sync_logs (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES workspaces(id),
    provider TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'done',
    items_synced INTEGER NOT NULL DEFAULT 0,
    items_new INTEGER NOT NULL DEFAULT 0,
    cursor TEXT,
    error TEXT,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_sync_logs_tenant_provider
    ON integration_sync_logs (tenant_id, provider, finished_at DESC);

CREATE TABLE IF NOT EXISTS webhook_events (
    id TEXT PRIMARY KEY,
    tenant_id TEXT REFERENCES workspaces(id),
    provider TEXT NOT NULL,
    event_type TEXT NOT NULL,
    external_id TEXT,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    signature_valid BOOLEAN NOT NULL DEFAULT FALSE,
    processed BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_webhook_events_provider
    ON webhook_events (provider, created_at DESC);

-- Sync cursor / last error live in integrations.config (JSONB):
--   {"sync_cursor": "<max updated_at>", "last_error": "<text>",
--    "items_synced_total": <int>}
-- No new columns on integrations; see app/connectors.py.
