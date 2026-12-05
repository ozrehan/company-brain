"""SQLAlchemy engine/session. SQLite for dev/test, PostgreSQL for prod.

Dialect is chosen purely from DATABASE_URL, so the same schema code runs
against both. Postgres gets pgvector/RLS in migrations/001_init_postgres.sql;
SQLite uses FTS5 + TF-IDF retrieval (see app/retrieval.py).
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import settings

connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(settings.DATABASE_URL, connect_args=connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Create all tables (dev/test). Production should use migrations."""
    from app import models  # noqa: F401  (registers models)

    Base.metadata.create_all(bind=engine)
    _ensure_fts()
    _ensure_phase2_columns()
    _ensure_phase3_columns()
    _ensure_phase5_columns()
    _ensure_phase6_columns()
    _ensure_demo_columns()


# Columns added in Phase 2. create_all() does not add columns to tables
# that already exist (e.g. a dev DB created in Phase 1), so add them here
# for SQLite; Postgres gets them from migrations/002_init_postgres.sql.
_PHASE3_COLUMNS = {
    "tasks": [("needs_info_question", "TEXT"), ("blocked_reason", "TEXT")],
    "task_steps": [("started_at", "TIMESTAMP"), ("finished_at", "TIMESTAMP"),
                   ("duration_ms", "INTEGER"), ("checkpoint", "TEXT DEFAULT '{}'")],
}
_PHASE2_COLUMNS = {
    "memory_facts": [("valid_from", "TIMESTAMP"), ("valid_to", "TIMESTAMP"),
                     ("conflict_flag", "BOOLEAN DEFAULT 0"),
                     ("conflict_with_id", "TEXT")],
    "entities": [("chunk_id", "TEXT")],
    "relationships": [("chunk_id", "TEXT"), ("confidence", "FLOAT DEFAULT 0.5")],
}


def _ensure_phase2_columns():
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    from sqlalchemy import text

    with engine.begin() as conn:
        for table, cols in _PHASE2_COLUMNS.items():
            existing = {r[1] for r in conn.execute(
                text(f"PRAGMA table_info({table})")).fetchall()}
            for name, ddl in cols:
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


_PHASE5_COLUMNS = {
    "datasets": [("retention_days", "INTEGER"), ("pii_redact", "BOOLEAN DEFAULT 0")],
    "dataset_versions": [("quality_report", "TEXT DEFAULT '{}'"),
                         ("schema", "TEXT DEFAULT '{}'")],
    "training_jobs": [("f1_score", "FLOAT"), ("per_label", "TEXT DEFAULT '{}'"),
                      ("recall_at_k", "TEXT DEFAULT '{}'"),
                      ("progress", "FLOAT DEFAULT 0.0"), ("logs", "TEXT DEFAULT '[]'"),
                      ("deployment_status", "TEXT DEFAULT 'not_required'"),
                      ("deployed_at", "TIMESTAMP"),
                      ("cloud_provider", "TEXT"), ("cloud_cost_estimate", "FLOAT")],
}


def _ensure_phase5_columns():
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    from sqlalchemy import text

    with engine.begin() as conn:
        for table, cols in _PHASE5_COLUMNS.items():
            existing = {r[1] for r in conn.execute(
                text(f"PRAGMA table_info({table})")).fetchall()}
            for name, ddl in cols:
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def _ensure_phase3_columns():
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    from sqlalchemy import text

    with engine.begin() as conn:
        for table, cols in _PHASE3_COLUMNS.items():
            existing = {r[1] for r in conn.execute(
                text(f"PRAGMA table_info({table})")).fetchall()}
            for name, ddl in cols:
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


_PHASE6_COLUMNS = {
    "tasks": [("workflow_template", "TEXT"), ("parent_task_id", "TEXT")],
}


def _ensure_phase6_columns():
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    from sqlalchemy import text

    with engine.begin() as conn:
        for table, cols in _PHASE6_COLUMNS.items():
            existing = {r[1] for r in conn.execute(
                text(f"PRAGMA table_info({table})")).fetchall()}
            for name, ddl in cols:
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


_DEMO_COLUMNS = {
    "users": [("is_demo", "BOOLEAN DEFAULT 0")],
    "workspaces": [("is_demo", "BOOLEAN DEFAULT 0")],
}


def _ensure_demo_columns():
    """Demo flags (v0.9.0). create_all() never adds columns to tables that
    already exist, and the live Postgres gets no migration step on deploy,
    so add them here at startup on both dialects. Postgres supports
    ADD COLUMN IF NOT EXISTS natively; SQLite needs the PRAGMA check."""
    from sqlalchemy import text

    with engine.begin() as conn:
        for table, cols in _DEMO_COLUMNS.items():
            if settings.DATABASE_URL.startswith("sqlite"):
                existing = {r[1] for r in conn.execute(
                    text(f"PRAGMA table_info({table})")).fetchall()}
                for name, ddl in cols:
                    if name not in existing:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
            else:
                for name, _ddl in cols:
                    conn.execute(text(
                        f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} "
                        "BOOLEAN NOT NULL DEFAULT FALSE"))


def _ensure_fts():
    """Create the SQLite FTS5 virtual table used by hybrid retrieval."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts "
                "USING fts5(chunk_id UNINDEXED, text)"
            )
        )
