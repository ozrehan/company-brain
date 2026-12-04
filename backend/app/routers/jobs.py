"""Background jobs API (Phase 3)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import security, worker
from app.database import get_db
from app.models import Job, User

router = APIRouter(prefix="/workspaces/{workspace_id}/jobs", tags=["jobs"])


def _out(j: Job):
    return {"id": j.id, "kind": j.kind, "ref_id": j.ref_id, "status": j.status,
            "payload": j.payload, "result": j.result, "error": j.error,
            "attempts": j.attempts, "max_retries": j.max_retries,
            "next_run_at": j.next_run_at.isoformat() if j.next_run_at else None,
            "started_at": j.started_at.isoformat() if j.started_at else None,
            "finished_at": j.finished_at.isoformat() if j.finished_at else None,
            "created_at": j.created_at.isoformat()}


@router.get("")
def list_jobs(workspace_id: str, user: User = Depends(security.get_current_user),
              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return [_out(j) for j in db.query(Job).filter(Job.tenant_id == workspace_id)
            .order_by(Job.created_at.desc()).limit(100).all()]


@router.get("/{job_id}")
def get_job(workspace_id: str, job_id: str,
            user: User = Depends(security.get_current_user),
            db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    j = db.query(Job).filter(Job.id == job_id, Job.tenant_id == workspace_id).first()
    if not j:
        raise HTTPException(status_code=404, detail="Job not found")
    return _out(j)


@router.post("/{job_id}/cancel")
def cancel_job(workspace_id: str, job_id: str,
               user: User = Depends(security.get_current_user),
               db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    j = db.query(Job).filter(Job.id == job_id, Job.tenant_id == workspace_id).first()
    if not j:
        raise HTTPException(status_code=404, detail="Job not found")
    if j.status in ("done", "dead_letter"):
        raise HTTPException(status_code=400, detail=f"Job already {j.status}")
    j.status = "cancelled"
    db.commit()
    return _out(j)
