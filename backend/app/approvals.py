"""Approval workflow helpers (create/list/decide), always audit-logged."""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.audit import audit
from app.models import Approval


def list_pending(db: Session, tenant_id: str) -> list[Approval]:
    return (db.query(Approval)
            .filter(Approval.tenant_id == tenant_id, Approval.status == "pending")
            .order_by(Approval.created_at.desc()).all())


def decide(db: Session, approval: Approval, decision: str, user_id: str) -> Approval:
    if approval.status != "pending":
        raise ValueError(f"Approval already {approval.status}")
    approval.status = "approved" if decision == "approve" else "rejected"
    approval.decided_by = user_id
    approval.decided_at = datetime.now(timezone.utc)
    db.commit()
    audit(db, f"approval.{approval.status}", tenant_id=approval.tenant_id,
          user_id=user_id, detail={"approval_id": approval.id, "action": approval.action})
    return approval
