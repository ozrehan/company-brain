"""Append-only audit log helper."""
from sqlalchemy.orm import Session

from app.models import AuditLog


def audit(db: Session, event: str, tenant_id: str | None = None,
          user_id: str | None = None, detail: dict | None = None) -> None:
    db.add(AuditLog(tenant_id=tenant_id, user_id=user_id, event=event, detail=detail or {}))
    db.commit()
