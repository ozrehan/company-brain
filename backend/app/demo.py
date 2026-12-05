"""No-login demo sessions (v0.9.0).

POST /api/v1/auth/demo creates a fresh, short-lived demo user + its own
demo workspace, seeded with the Acme sample documents, and returns a
normal JWT that is scoped to that workspace ONLY.

Safety — this is an additional path, not a backdoor:
- Every demo click mints a NEW user and a NEW workspace. Demo sessions
  never share a workspace, so one visitor's uploads/questions are never
  visible to another visitor.
- The token is a normal JWT with a 60-minute expiry and a ``demo`` claim.
  security.get_current_user rejects any token whose demo claim does not
  match the user it names.
- Isolation is the same membership check every other endpoint uses:
  require_membership(workspace_id, user, db) only passes for workspaces
  the caller is a member of. A demo user is a member of exactly one
  workspace, so every other workspace (real or another demo's) returns
  404 — including workspace list, documents, Ask AI, tasks, admin.
- The demo user is a ``member`` of its demo workspace, never owner/admin:
  inviting members, changing roles, connecting integrations, and the
  credential vault all require ``admin`` and are already refused for it.
- Demo users cannot sign in with a password: the demo user is created
  with a random, unusable password hash, /auth/login refuses demo
  accounts, and /auth/register refuses the demo email domain.
- Anti-abuse: at most 100 demo sessions per hour (429 beyond that).
  Demo workspaces are NOT auto-deleted yet — see the TODO in
  create_demo_session; the free Postgres expires 2027-01-03 in any case.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app import ingestion, security
from app.audit import audit
from app.config import settings
from app.models import Chunk, CompanyProfile, Document, Membership, User, Workspace

DEMO_TOKEN_EXPIRE_MINUTES = 60
DEMO_EMAIL_DOMAIN = "demo.companybrain.app"
DEMO_WORKSPACE_NAME = "Acme Corp (Demo)"
DEMO_SESSIONS_PER_HOUR = 100

# Seeded into every fresh demo workspace. Bundled under backend/app/demo_docs
# (copies of docs/sample_docs/acme_*) so the backend stays self-contained
# in the Docker image, which only copies backend/; the repo copies are the
# fallback if the bundle is ever missing.
DEMO_DOCS = ["acme_handbook.txt", "acme_invoices.csv",
             "acme_q3_retention_memo.txt", "acme_sales_pipeline.csv",
             "acme_support_tickets.csv"]


def _demo_docs_dir() -> str:
    bundled = os.path.join(os.path.dirname(__file__), "demo_docs")
    if os.path.isdir(bundled):
        return bundled
    return os.path.join(os.path.dirname(__file__), "..", "..", "docs", "sample_docs")


def _seed_demo_docs(db: Session, workspace_id: str, user_id: str) -> int:
    """Ingest the Acme sample docs into the demo workspace (same pipeline
    as a normal upload: extract, chunk, FTS, entities, embeddings).
    Idempotent per workspace (sha256 dedup). Returns docs seeded."""
    seeded = 0
    for filename in DEMO_DOCS:
        path = os.path.join(_demo_docs_dir(), filename)
        if not os.path.isfile(path):
            continue
        with open(path, "rb") as f:
            data = f.read()
        try:
            extracted = ingestion.extract_text(filename, data)
        except ValueError:
            continue
        digest = ingestion.sha256(data)
        if db.query(Document).filter(Document.tenant_id == workspace_id,
                                     Document.sha256 == digest).first():
            seeded += 1
            continue
        doc = Document(tenant_id=workspace_id, filename=filename,
                       content_type="text/plain", size_bytes=len(data),
                       sha256=digest, pii_flagged=bool(extracted.pii_types),
                       pii_types=extracted.pii_types, uploaded_by=user_id)
        db.add(doc)
        db.commit()
        chunks = ingestion.chunk_text(extracted.text)
        for i, piece in enumerate(chunks):
            c = Chunk(tenant_id=workspace_id, document_id=doc.id, text=piece, chunk_index=i)
            db.add(c)
            db.commit()
            if settings.DATABASE_URL.startswith("sqlite"):
                db.execute(sql_text("INSERT INTO chunk_fts(chunk_id, text) VALUES (:cid, :t)"),
                           {"cid": c.id, "t": piece})
                db.commit()
        seeded += 1
        # Knowledge graph + memory fact + embeddings: best-effort, exactly
        # like the upload endpoint — seeding must not fail on these.
        from app import embeddings as emb_mod
        from app import memory as memory_mod
        try:
            memory_mod.extract_entities(db, workspace_id, doc)
            memory_mod.record_fact(db, workspace_id, kind="fact",
                                   content=f"Document '{doc.filename}' uploaded and indexed "
                                           f"({len(chunks)} chunks).",
                                   source_type="document", source_id=doc.id,
                                   source_name=doc.filename, confidence=1.0)
        except Exception:
            pass
        try:
            emb_mod.index_missing_chunks(db, workspace_id)
        except Exception:
            pass
    # A company profile so Ask AI answers cite Acme context like a real space.
    if not db.query(CompanyProfile).filter(CompanyProfile.tenant_id == workspace_id).first():
        db.add(CompanyProfile(
            tenant_id=workspace_id, industry="Software",
            mission="Acme Corp is a fictional demo company used to explore Company Brain.",
            products=["Acme Cloud"], departments=["Sales", "Support", "Engineering"],
            goals=["Improve customer retention in Q3"], policies=[],
            updated_by=user_id))
        db.commit()
    return seeded


def _demo_sessions_this_hour(db: Session) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
    recent = (db.query(Workspace)
              .filter(Workspace.is_demo.is_(True))
              .order_by(Workspace.created_at.desc())
              .limit(DEMO_SESSIONS_PER_HOUR + 1).all())
    count = 0
    for ws in recent:
        ts = ws.created_at
        if ts is None:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if ts >= cutoff:
            count += 1
    return count


def create_demo_session(db: Session) -> tuple[User, Workspace]:
    """Mint one demo user + one demo workspace, seed it, return both.

    TODO: demo workspaces are never auto-deleted. Add a periodic cleanup
    (e.g. delete demo workspaces + their tenant rows older than 24h) once
    a worker/scheduler owns it — deleting a workspace needs cascading
    deletes across every tenant table, so it is deliberately not done
    ad-hoc here.
    """
    if _demo_sessions_this_hour(db) >= DEMO_SESSIONS_PER_HOUR:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Too many demo sessions right now — try again later")
    suffix = uuid.uuid4().hex[:12]
    user = User(email=f"demo-{suffix}@{DEMO_EMAIL_DOMAIN}",
                full_name="Demo Explorer",
                # Random, unusable password: demo accounts never sign in
                # with a password (login also refuses them explicitly).
                password_hash=security.hash_password(str(uuid.uuid4())),
                is_demo=True)
    db.add(user)
    db.commit()
    ws = Workspace(name=DEMO_WORKSPACE_NAME, industry="Software",
                   description="Demo company space with sample Acme documents. "
                               "Nothing here is saved to a real account.",
                   created_by=user.id, is_demo=True)
    db.add(ws)
    db.commit()
    # Member, not owner/admin: invite, role changes, integrations and the
    # credential vault all require admin and stay closed to demo users.
    db.add(Membership(user_id=user.id, workspace_id=ws.id, role="member"))
    db.commit()
    _seed_demo_docs(db, ws.id, user.id)
    audit(db, "auth.demo", tenant_id=ws.id, user_id=user.id,
          detail={"email": user.email})
    return user, ws


def create_demo_token(user: User) -> str:
    return security.create_token(user.id, expires_minutes=DEMO_TOKEN_EXPIRE_MINUTES,
                                 demo=True)
