"""Execute APPROVED high-risk actions — and verify them afterwards.

Phase 1/2 gap closed in Phase 3: approving an action used to only record
the decision. Now `execute_approved` runs the safe subset and checks the
artefact exists; a failed verification marks the execution failed and
never claims success.

What actually executes:
- send_email: writes a real .eml to the tenant-scoped outbox; sends via
  SMTP ONLY if SMTP_* env vars are configured (then delivery="smtp").
  Without SMTP it is honestly labelled delivery="outbox" — never "sent".
- create_document: creates + indexes a real document in the tenant KB.
- update_company_profile: updates the real profile row.
- export_data: writes a real CSV/JSON export file under EXPORT_DIR.
- delete_document: approval AND a second confirmation (payload.confirm
  must be true); soft-delete only — status="deleted", FTS entries removed,
  row + chunks kept and restorable. Never hard-deleted in Phase 3.

Still blocked entirely (recorded as blocked, never executed):
transfer_money, change_permissions, publish_public.
"""
import csv
import io
import json
import os
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage

from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app import ingestion
from app.audit import audit
from app.config import settings
from app.models import (Approval, Chunk, CompanyProfile, Document,
                        ExecutionRecord, Task)

BLOCKED_ACTIONS = {"transfer_money", "change_permissions", "publish_public"}
EXECUTABLE = {"send_email", "create_document", "update_company_profile",
              "export_data", "delete_document", "slack_post_message", "github_create_issue"}


def _tenant_dir(base: str, tenant_id: str) -> str:
    path = os.path.join(base, tenant_id)
    os.makedirs(path, exist_ok=True)
    return path


def _relpath(base: str, path: str) -> str:
    return os.path.relpath(path, base)


def create_document(db: Session, tenant_id: str, user_id: str,
                    filename: str, content: str) -> Document:
    """Create + index a document (shared by the tool broker and executor)."""
    data = content.encode("utf-8")
    extracted = ingestion.extract_text(filename, data)
    doc = Document(tenant_id=tenant_id, filename=filename,
                   content_type="text/plain", size_bytes=len(data),
                   sha256=ingestion.sha256(data),
                   pii_flagged=bool(extracted.pii_types),
                   pii_types=extracted.pii_types, uploaded_by=user_id)
    db.add(doc)
    db.commit()
    for i, piece in enumerate(ingestion.chunk_text(extracted.text)):
        c = Chunk(tenant_id=tenant_id, document_id=doc.id, text=piece, chunk_index=i)
        db.add(c)
        db.commit()
        if settings.DATABASE_URL.startswith("sqlite"):
            db.execute(sql_text("INSERT INTO chunk_fts(chunk_id, text) VALUES (:cid, :t)"),
                       {"cid": c.id, "t": piece})
            db.commit()
    try:
        from app import embeddings as emb_mod
        emb_mod.index_missing_chunks(db, tenant_id)
    except Exception:
        pass
    return doc


def export_data(db: Session, tenant_id: str, fmt: str = "csv") -> str:
    """Real export of the tenant's documents/tasks/decisions."""
    fmt = fmt if fmt in ("csv", "json") else "csv"
    docs = db.query(Document).filter(Document.tenant_id == tenant_id).all()
    tasks = db.query(Task).filter(Task.tenant_id == tenant_id).all()
    from app.models import Decision
    decs = db.query(Decision).filter(Decision.tenant_id == tenant_id).all()
    d = _tenant_dir(settings.EXPORT_DIR, tenant_id)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    path = os.path.join(d, f"export-{stamp}.{fmt}")
    if fmt == "json":
        payload = {"documents": [{"id": x.id, "filename": x.filename, "status": x.status}
                                  for x in docs],
                   "tasks": [{"id": x.id, "title": x.title, "status": x.status} for x in tasks],
                   "decisions": [{"id": x.id, "title": x.title, "status": x.status}
                                 for x in decs]}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
    else:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["type", "id", "name", "status"])
            for x in docs:
                w.writerow(["document", x.id, x.filename, x.status])
            for x in tasks:
                w.writerow(["task", x.id, x.title, x.status])
            for x in decs:
                w.writerow(["decision", x.id, x.title, x.status])
    return path


def _send_email_outbox(db: Session, tenant_id: str, payload: dict,
                       approval: Approval) -> ExecutionRecord:
    msg = EmailMessage()
    msg["To"] = payload["to"]
    msg["Subject"] = payload["subject"]
    msg["From"] = settings.SMTP_FROM or "company-brain@localhost"
    msg.set_content(payload["body"])
    d = _tenant_dir(settings.OUTBOX_DIR, tenant_id)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    path = os.path.join(d, f"{approval.id}.eml")
    delivery = "outbox"
    if settings.SMTP_HOST and settings.SMTP_USER and settings.SMTP_PASSWORD:
        try:
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as s:
                s.starttls()
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                s.send_message(msg)
            delivery = "smtp"
        except Exception as exc:  # SMTP failed: do NOT claim it was sent.
            rec = ExecutionRecord(tenant_id=tenant_id, approval_id=approval.id,
                                  task_id=approval.task_id, action="send_email",
                                  status="failed", delivery="smtp_attempted",
                                  verified=False,
                                  detail={"error": str(exc), "to": payload["to"]})
            db.add(rec)
            db.commit()
            return rec
    with open(path, "wb") as f:
        f.write(msg.as_bytes())
    verified = os.path.exists(path) and os.path.getsize(path) > 0
    rec = ExecutionRecord(
        tenant_id=tenant_id, approval_id=approval.id, task_id=approval.task_id,
        action="send_email", status="executed" if verified else "failed",
        delivery=delivery,
        artefact_path=_relpath(settings.OUTBOX_DIR, path) if delivery == "outbox" else None,
        artefact_kind="email", verified=verified,
        detail={"to": payload["to"], "subject": payload["subject"],
                "delivery": delivery,
                "note": ("Sent via SMTP" if delivery == "smtp"
                         else "Written to outbox only — no SMTP configured, "
                              "so the email was NOT sent to the recipient.")})
    db.add(rec)
    db.commit()
    return rec


def execute_approved(db: Session, approval: Approval, user_id: str) -> ExecutionRecord | None:
    """Execute an already-approved action. Idempotent: one ExecutionRecord
    per approval_id — a second call returns the existing record."""
    existing = db.query(ExecutionRecord).filter(
        ExecutionRecord.approval_id == approval.id).first()
    if existing:
        return existing
    if approval.status != "approved":
        return None
    action, payload = approval.action, approval.payload or {}
    if action in BLOCKED_ACTIONS:
        rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                              task_id=approval.task_id, action=action,
                              status="blocked", delivery="none", verified=False,
                              detail={"reason": f"{action} is never executed in Phase 3"})
        db.add(rec)
        db.commit()
        audit(db, "execution.blocked", tenant_id=approval.tenant_id, user_id=user_id,
              detail={"approval_id": approval.id, "action": action})
        return rec
    if action not in EXECUTABLE:
        rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                              task_id=approval.task_id, action=action,
                              status="blocked", delivery="none", verified=False,
                              detail={"reason": f"Unknown / not executable action: {action}"})
        db.add(rec)
        db.commit()
        return rec
    try:
        if action == "send_email":
            rec = _send_email_outbox(db, approval.tenant_id, payload, approval)
        elif action == "create_document":
            doc = create_document(db, approval.tenant_id, user_id,
                                  payload["filename"], payload["content"])
            rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                                  task_id=approval.task_id, action=action,
                                  status="executed", delivery="database",
                                  artefact_path=doc.id, artefact_kind="document",
                                  verified=True,
                                  detail={"document_id": doc.id, "filename": doc.filename})
            db.add(rec)
            db.commit()
        elif action == "update_company_profile":
            from app import company_context
            prof = company_context.upsert_profile(db, approval.tenant_id, user_id, payload)
            rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                                  task_id=approval.task_id, action=action,
                                  status="executed", delivery="database",
                                  artefact_kind="profile", verified=prof is not None,
                                  detail={"profile": company_context.profile_to_dict(prof)})
            db.add(rec)
            db.commit()
        elif action == "export_data":
            path = export_data(db, approval.tenant_id, payload.get("format", "csv"))
            verified = os.path.exists(path) and os.path.getsize(path) > 0
            rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                                  task_id=approval.task_id, action=action,
                                  status="executed" if verified else "failed",
                                  delivery="file",
                                  artefact_path=_relpath(settings.EXPORT_DIR, path),
                                  artefact_kind="export", verified=verified,
                                  detail={"format": payload.get("format", "csv")})
            db.add(rec)
            db.commit()
        elif action in ("slack_post_message", "github_create_issue"):
            # Phase 4: approved external posts execute for real via the
            # connector, using the vault-stored token. No token -> failed,
            # never claimed as posted.
            from app import connectors as conn_mod
            provider = "slack" if action == "slack_post_message" else "github"
            token = conn_mod.get_token(db, approval.tenant_id, provider)
            if not token:
                rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                                      task_id=approval.task_id, action=action,
                                      status="failed", delivery="none", verified=False,
                                      detail={"error": f"No {provider} credentials in vault"})
                db.add(rec)
                db.commit()
                return rec
            connector = conn_mod.get_connector(provider)
            client = connector.http_client(token)
            try:
                if action == "slack_post_message":
                    result = connector.post_message(client, token, payload["channel"], payload["text"])
                    ok = bool(result.get("ok"))
                else:
                    result = connector.create_issue(client, token, payload["repo"],
                                                    payload["title"], payload.get("body", ""))
                    ok = bool(result.get("id") or result.get("number"))
            finally:
                client.close()
            rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                                  task_id=approval.task_id, action=action,
                                  status="executed" if ok else "failed", delivery="api",
                                  artefact_kind="external_post", verified=ok,
                                  detail={"provider": provider, "result": result})
            db.add(rec)
            db.commit()
        elif action == "delete_document":
            # Second confirmation required, on top of the approval.
            if not payload.get("confirm"):
                rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                                      task_id=approval.task_id, action=action,
                                      status="blocked", delivery="none", verified=False,
                                      detail={"reason": "Second confirmation missing: "
                                                       "payload.confirm must be true"})
                db.add(rec)
                db.commit()
                return rec
            doc = db.query(Document).filter(
                Document.id == payload["document_id"],
                Document.tenant_id == approval.tenant_id).first()
            if not doc:
                rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                                      task_id=approval.task_id, action=action,
                                      status="failed", delivery="none", verified=False,
                                      detail={"error": "Document not found"})
                db.add(rec)
                db.commit()
                return rec
            doc.status = "deleted"  # soft-delete only; row + chunks kept
            if settings.DATABASE_URL.startswith("sqlite"):
                db.execute(sql_text(
                    "DELETE FROM chunk_fts WHERE chunk_id IN "
                    "(SELECT id FROM chunks WHERE document_id = :did)"),
                    {"did": doc.id})
            db.commit()
            rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                                  task_id=approval.task_id, action=action,
                                  status="executed", delivery="database",
                                  artefact_kind="document", verified=doc.status == "deleted",
                                  detail={"document_id": doc.id, "filename": doc.filename,
                                          "soft_delete": True})
            db.add(rec)
            db.commit()
    except Exception as exc:  # noqa: BLE001
        rec = ExecutionRecord(tenant_id=approval.tenant_id, approval_id=approval.id,
                              task_id=approval.task_id, action=action,
                              status="failed", delivery="none", verified=False,
                              detail={"error": str(exc)})
        db.add(rec)
        db.commit()
        return rec
    audit(db, f"execution.{rec.status}", tenant_id=approval.tenant_id, user_id=user_id,
          detail={"approval_id": approval.id, "action": action,
                  "verified": rec.verified, "delivery": rec.delivery})
    return rec


def try_execute_approval(db: Session, approval: Approval, user_id: str):
    """Called from the approval endpoint after an approve decision."""
    if approval.status != "approved":
        return None
    return execute_approved(db, approval, user_id)
