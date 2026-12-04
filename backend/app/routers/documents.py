import os

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app import ingestion, security
from app.audit import audit
from app.config import settings
from app.database import get_db
from app.models import Chunk, Document, User

router = APIRouter(prefix="/workspaces/{workspace_id}/documents", tags=["documents"])


def _ws(workspace_id, user, db, role="member"):
    return security.require_membership(workspace_id, user, db, min_role=role)


@router.post("", status_code=201)
async def upload_document(workspace_id: str, file: UploadFile = File(...),
                          user: User = Depends(security.get_current_user),
                          db: Session = Depends(get_db)):
    _ws(workspace_id, user, db)
    data = await file.read()
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large")
    try:
        extracted = ingestion.extract_text(file.filename, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    digest = ingestion.sha256(data)
    existing = db.query(Document).filter(
        Document.tenant_id == workspace_id, Document.sha256 == digest).first()
    if existing:
        return {"id": existing.id, "filename": existing.filename,
                "status": "duplicate", "message": "Identical document already uploaded"}
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    doc = Document(tenant_id=workspace_id, filename=file.filename,
                   content_type=file.content_type, size_bytes=len(data),
                   sha256=digest, pii_flagged=bool(extracted.pii_types),
                   pii_types=extracted.pii_types, uploaded_by=user.id)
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
    audit(db, "document.upload", tenant_id=workspace_id, user_id=user.id,
          detail={"document_id": doc.id, "filename": doc.filename,
                  "chunks": len(chunks), "pii": extracted.pii_types})
    # Persistent memory + knowledge graph (Phase 2 extraction) + embeddings.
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
        pass  # extraction is best-effort; the upload itself already succeeded
    # Phase 2: incremental embedding index (only this document's chunks)
    # + conflict detection against previously uploaded documents.
    try:
        emb_mod.index_missing_chunks(db, workspace_id)
    except Exception:
        pass
    try:
        memory_mod.detect_conflicts_for_document(db, workspace_id, doc)
    except Exception:
        pass
    return {"id": doc.id, "filename": doc.filename, "status": doc.status,
            "chunks": len(chunks), "pii_flagged": doc.pii_flagged,
            "pii_types": extracted.pii_types}


@router.get("")
def list_documents(workspace_id: str, user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    _ws(workspace_id, user, db)
    docs = db.query(Document).filter(Document.tenant_id == workspace_id).all()
    return [{"id": d.id, "filename": d.filename, "status": d.status,
             "size_bytes": d.size_bytes, "pii_flagged": d.pii_flagged,
             "pii_types": d.pii_types, "created_at": d.created_at.isoformat(),
             "chunks": db.query(Chunk).filter(Chunk.document_id == d.id).count()}
            for d in docs]


@router.get("/{document_id}")
def get_document(workspace_id: str, document_id: str,
                 user: User = Depends(security.get_current_user),
                 db: Session = Depends(get_db)):
    _ws(workspace_id, user, db)
    doc = db.query(Document).filter(
        Document.id == document_id, Document.tenant_id == workspace_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    chunks = db.query(Chunk).filter(Chunk.document_id == doc.id).order_by(Chunk.chunk_index).all()
    return {"id": doc.id, "filename": doc.filename, "status": doc.status,
            "pii_flagged": doc.pii_flagged, "pii_types": doc.pii_types,
            "chunks": [{"id": c.id, "index": c.chunk_index, "text": c.text} for c in chunks]}


@router.delete("/{document_id}")
def delete_document(workspace_id: str, document_id: str,
                    user: User = Depends(security.get_current_user),
                    db: Session = Depends(get_db)):
    # Phase 3: soft-delete only — the row + chunks are kept and restorable.
    # Hard deletion never happens in Phase 3.
    _ws(workspace_id, user, db, role="admin")
    doc = db.query(Document).filter(
        Document.id == document_id, Document.tenant_id == workspace_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    doc.status = "deleted"
    if settings.DATABASE_URL.startswith("sqlite"):
        db.execute(sql_text(
            "DELETE FROM chunk_fts WHERE chunk_id IN "
            "(SELECT id FROM chunks WHERE document_id = :did)"), {"did": doc.id})
    db.commit()
    audit(db, "document.delete.soft", tenant_id=workspace_id, user_id=user.id,
          detail={"document_id": document_id, "filename": doc.filename})
    return {"deleted": document_id, "soft_delete": True}


@router.post("/{document_id}/restore")
def restore_document(workspace_id: str, document_id: str,
                     user: User = Depends(security.get_current_user),
                     db: Session = Depends(get_db)):
    _ws(workspace_id, user, db, role="admin")
    doc = db.query(Document).filter(
        Document.id == document_id, Document.tenant_id == workspace_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    doc.status = "indexed"
    for c in db.query(Chunk).filter(Chunk.document_id == doc.id).all():
        if settings.DATABASE_URL.startswith("sqlite"):
            db.execute(sql_text(
                "INSERT OR IGNORE INTO chunk_fts(chunk_id, text) VALUES (:cid, :t)"),
                {"cid": c.id, "t": c.text})
    db.commit()
    audit(db, "document.restore", tenant_id=workspace_id, user_id=user.id,
          detail={"document_id": document_id, "filename": doc.filename})
    return {"restored": document_id, "status": doc.status}
