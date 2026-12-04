from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import decisions as dec_mod
from app import memory as mem_mod
from app import security
from app.database import get_db
from app.models import Decision, User
from app.schemas import DecisionDecideIn, DecisionOutcomeIn

router = APIRouter(prefix="/workspaces/{workspace_id}/decisions", tags=["decisions"])


def _out(d: Decision):
    return {"id": d.id, "task_id": d.task_id, "title": d.title, "options": d.options,
            "evidence": d.evidence, "decision": d.decision,
            "decided_by": d.decided_by, "confidence": d.confidence,
            "risk": d.risk, "status": d.status, "outcome": d.outcome,
            "created_at": d.created_at.isoformat()}


@router.get("")
def list_decisions(workspace_id: str, user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return [_out(d) for d in db.query(Decision)
            .filter(Decision.tenant_id == workspace_id)
            .order_by(Decision.created_at.desc()).all()]


@router.post("/{decision_id}")
def decide_one(workspace_id: str, decision_id: str, data: DecisionDecideIn,
               user: User = Depends(security.get_current_user),
               db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    d = db.query(Decision).filter(Decision.id == decision_id,
                                  Decision.tenant_id == workspace_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Decision not found")
    try:
        d = dec_mod.decide(db, d, data.decision, user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _out(d)


@router.post("/{decision_id}/outcome")
def set_outcome(workspace_id: str, decision_id: str, data: DecisionOutcomeIn,
                user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    """Link a decision to its outcome (Phase 2 decision memory)."""
    security.require_membership(workspace_id, user, db, min_role="admin")
    d = db.query(Decision).filter(Decision.id == decision_id,
                                  Decision.tenant_id == workspace_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Decision not found")
    d.outcome = data.outcome
    db.commit()
    mem_mod.record_fact(db, workspace_id, kind="decision",
                        content=f"Decision '{d.title}' outcome: {data.outcome}",
                        source_type="decision", source_id=d.id, confidence=0.9)
    return _out(d)
