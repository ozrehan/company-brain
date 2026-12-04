from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import security
from app.audit import audit
from app.database import get_db
from app.models import Approval, AuditLog, Document, Task, User
from app.schemas import ApprovalDecideIn, CredentialIn, PolicyIn
from app.approvals import decide, list_pending

router = APIRouter(prefix="/workspaces/{workspace_id}/admin", tags=["admin"])


@router.get("/overview")
def overview(workspace_id: str, user: User = Depends(security.get_current_user),
             db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return {
        "documents": db.query(Document).filter(Document.tenant_id == workspace_id).count(),
        "tasks": db.query(Task).filter(Task.tenant_id == workspace_id).count(),
        "pending_approvals": db.query(Approval).filter(
            Approval.tenant_id == workspace_id, Approval.status == "pending").count(),
        "audit_events": db.query(AuditLog).filter(AuditLog.tenant_id == workspace_id).count(),
    }


@router.get("/approvals")
def approvals(workspace_id: str, user: User = Depends(security.get_current_user),
              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    return [{"id": a.id, "action": a.action, "payload": a.payload, "status": a.status,
             "task_id": a.task_id, "created_at": a.created_at.isoformat()}
            for a in list_pending(db, workspace_id)]


@router.post("/approvals/{approval_id}")
def decide_approval(workspace_id: str, approval_id: str, data: ApprovalDecideIn,
                    user: User = Depends(security.get_current_user),
                    db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    ap = db.query(Approval).filter(
        Approval.id == approval_id, Approval.tenant_id == workspace_id).first()
    if not ap:
        raise HTTPException(status_code=404, detail="Approval not found")
    try:
        ap = decide(db, ap, data.decision, user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    # Phase 3: approving now EXECUTES the safe subset (verified afterwards).
    execution = None
    if ap.status == "approved":
        from app.executor import try_execute_approval
        execution = try_execute_approval(db, ap, user.id)
    return {"id": ap.id, "status": ap.status, "action": ap.action,
            "execution": ({"id": execution.id, "status": execution.status,
                           "delivery": execution.delivery,
                           "artefact_path": execution.artefact_path,
                           "artefact_kind": execution.artefact_kind,
                           "verified": execution.verified,
                           "detail": execution.detail}
                          if execution else None),
            "note": ("Approved action executed and verified."
                     if execution and execution.status == "executed"
                     else "Approved action was blocked / failed — see execution record."
                     if execution else
                     "Approval recorded (rejected, so nothing was executed).")}


@router.get("/audit")
def audit_log(workspace_id: str, user: User = Depends(security.get_current_user),
              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    rows = (db.query(AuditLog).filter(AuditLog.tenant_id == workspace_id)
            .order_by(AuditLog.created_at.desc()).limit(100).all())
    return [{"id": r.id, "event": r.event, "user_id": r.user_id,
             "detail": r.detail, "created_at": r.created_at.isoformat()} for r in rows]


# ---- Autonomy policy, credential vault, evaluation metrics ----

@router.get("/policy")
def get_policy(workspace_id: str, user: User = Depends(security.get_current_user),
               db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    from app.decisions import get_policy as _get_policy
    p = _get_policy(db, workspace_id)
    return {"auto_approve_low_risk": p.auto_approve_low_risk,
            "auto_approve_medium_risk": p.auto_approve_medium_risk,
            "allow_draft_email": p.allow_draft_email,
            "allow_external_send": p.allow_external_send,
            "max_agent_steps": p.max_agent_steps}


@router.put("/policy")
def set_policy(workspace_id: str, data: PolicyIn,
               user: User = Depends(security.get_current_user),
               db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    from app.decisions import get_policy as _get_policy
    from app.models import AutonomyPolicy as _AP
    p = _get_policy(db, workspace_id)
    p.auto_approve_low_risk = data.auto_approve_low_risk
    p.auto_approve_medium_risk = data.auto_approve_medium_risk
    p.allow_draft_email = data.allow_draft_email
    p.allow_external_send = data.allow_external_send
    p.max_agent_steps = data.max_agent_steps
    p.updated_by = user.id
    db.commit()
    audit(db, "policy.updated", tenant_id=workspace_id, user_id=user.id,
          detail={"auto_approve_low_risk": data.auto_approve_low_risk,
                  "auto_approve_medium_risk": data.auto_approve_medium_risk})
    return {"auto_approve_low_risk": p.auto_approve_low_risk,
            "auto_approve_medium_risk": p.auto_approve_medium_risk,
            "allow_draft_email": p.allow_draft_email,
            "allow_external_send": p.allow_external_send,
            "max_agent_steps": p.max_agent_steps}


@router.get("/metrics")
def get_metrics(workspace_id: str, user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    from app.eval import metrics as _metrics
    return _metrics(db, workspace_id)


@router.get("/workers/health")
def workers_health(workspace_id: str, user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    from app import worker as _worker
    return _worker.worker_health()


@router.get("/executions")
def list_executions(workspace_id: str, user: User = Depends(security.get_current_user),
                    db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    from app.models import ExecutionRecord
    rows = (db.query(ExecutionRecord).filter(ExecutionRecord.tenant_id == workspace_id)
            .order_by(ExecutionRecord.created_at.desc()).limit(100).all())
    return [{"id": r.id, "action": r.action, "status": r.status,
             "delivery": r.delivery, "artefact_path": r.artefact_path,
             "artefact_kind": r.artefact_kind, "verified": r.verified,
             "task_id": r.task_id, "approval_id": r.approval_id,
             "detail": r.detail, "created_at": r.created_at.isoformat()} for r in rows]


@router.get("/artefacts/{kind}/{filename}")
def download_artefact(workspace_id: str, kind: str, filename: str,
                      user: User = Depends(security.get_current_user),
                      db: Session = Depends(get_db)):
    """Download a tenant-scoped execution artefact (outbox .eml / export).
    Path traversal is rejected; only files under this tenant's dir."""
    import os
    from fastapi.responses import FileResponse
    security.require_membership(workspace_id, user, db)
    if kind not in ("outbox", "export"):
        raise HTTPException(status_code=400, detail="Unknown artefact kind")
    if "/" in filename or "\\" in filename or filename.startswith("."):
        raise HTTPException(status_code=400, detail="Invalid filename")
    from app.config import settings
    base = settings.OUTBOX_DIR if kind == "outbox" else settings.EXPORT_DIR
    path = os.path.realpath(os.path.join(base, workspace_id, filename))
    allowed = os.path.realpath(os.path.join(base, workspace_id))
    if not path.startswith(allowed + os.sep) or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Artefact not found")
    return FileResponse(path)


@router.get("/vault")
def list_vault(workspace_id: str, user: User = Depends(security.get_current_user),
               db: Session = Depends(get_db)):
    """Vault metadata only — values are never returned."""
    security.require_membership(workspace_id, user, db, min_role="admin")
    from app.models import Credential
    rows = db.query(Credential).filter(Credential.tenant_id == workspace_id).all()
    return [{"id": r.id, "name": r.name, "provider": r.provider,
             "created_at": r.created_at.isoformat(),
             "rotated_at": r.rotated_at.isoformat() if r.rotated_at else None}
            for r in rows]


@router.post("/vault", status_code=201)
def store_credential(workspace_id: str, data: CredentialIn,
                     user: User = Depends(security.get_current_user),
                     db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    from app import vault as vault_mod
    from app.models import Credential
    try:
        encrypted = vault_mod.encrypt(data.value)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    row = Credential(tenant_id=workspace_id, name=data.name, provider=data.provider,
                     encrypted_value=encrypted, created_by=user.id)
    db.add(row)
    db.commit()
    audit(db, "vault.store", tenant_id=workspace_id, user_id=user.id,
          detail={"credential_id": row.id, "provider": data.provider})
    return {"id": row.id, "name": row.name, "provider": row.provider,
            "note": "Stored encrypted. The value is never returned by the API."}


@router.delete("/vault/{credential_id}")
def revoke_credential(workspace_id: str, credential_id: str,
                      user: User = Depends(security.get_current_user),
                      db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    from app.models import Credential
    row = db.query(Credential).filter(Credential.id == credential_id,
                                      Credential.tenant_id == workspace_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Credential not found")
    db.delete(row)
    db.commit()
    audit(db, "vault.revoke", tenant_id=workspace_id, user_id=user.id,
          detail={"credential_id": credential_id})
    return {"revoked": credential_id}
