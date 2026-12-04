from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import orchestrator, security, worker
from app.audit import audit
from app.database import get_db
from app.models import ExecutionRecord, Task, TaskStep, User
from app.schemas import TaskIn

router = APIRouter(prefix="/workspaces/{workspace_id}/tasks", tags=["tasks"])


def _step_out(s: TaskStep):
    return {"id": s.id, "agent_id": s.agent_id, "tool": s.tool, "status": s.status,
            "input": s.input_data, "output": s.output_data, "error": s.error,
            "attempts": s.attempts,
            "started_at": s.started_at.isoformat() if s.started_at else None,
            "finished_at": s.finished_at.isoformat() if s.finished_at else None,
            "duration_ms": s.duration_ms, "checkpoint": s.checkpoint or {}}


def _task_out(t: Task, db: Session):
    steps = db.query(TaskStep).filter(TaskStep.task_id == t.id).all()
    return {"id": t.id, "title": t.title, "objective": t.objective,
            "status": t.status, "plan": t.plan, "result": t.result,
            "needs_info_question": t.needs_info_question,
            "blocked_reason": t.blocked_reason,
            "created_at": t.created_at.isoformat(), "steps": [_step_out(s) for s in steps]}


def _create_task_row(db, workspace_id, data, user):
    key = data.idempotency_key
    if key:
        existing = db.query(Task).filter(Task.idempotency_key == key,
                                         Task.tenant_id == workspace_id).first()
        if existing:
            return existing, True
    task = Task(tenant_id=workspace_id, title=data.title or data.objective[:80],
                objective=data.objective, idempotency_key=key,
                plan=orchestrator.plan_task(data.objective), created_by=user.id)
    db.add(task)
    db.commit()
    audit(db, "task.create", tenant_id=workspace_id, user_id=user.id,
          detail={"task_id": task.id, "objective": data.objective[:200]})
    return task, False


@router.post("", status_code=201)
def create_task(workspace_id: str, data: TaskIn,
                user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    task, _dup = _create_task_row(db, workspace_id, data, user)
    task = orchestrator.run_task(db, task)
    return _task_out(task, db)


@router.post("/async", status_code=202)
def create_task_async(workspace_id: str, data: TaskIn,
                      user: User = Depends(security.get_current_user),
                      db: Session = Depends(get_db)):
    """Create the task and run it in the background worker. Returns the
    task (pending) + job immediately; poll GET /tasks/{id} or /jobs."""
    security.require_membership(workspace_id, user, db)
    task, dup = _create_task_row(db, workspace_id, data, user)
    if dup:
        return {"task": _task_out(task, db), "job": None, "duplicate": True}
    job = worker.enqueue_job(db, workspace_id, "task_run",
                             {"task_id": task.id}, ref_id=task.id,
                             user_id=user.id,
                             idempotency_key=f"task-run-{task.id}")
    worker.ensure_worker_started()
    return {"task": _task_out(task, db), "job": {"id": job.id, "status": job.status},
            "duplicate": False}


@router.get("")
def list_tasks(workspace_id: str, user: User = Depends(security.get_current_user),
               db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    tasks = (db.query(Task).filter(Task.tenant_id == workspace_id)
             .order_by(Task.created_at.desc()).all())
    return [_task_out(t, db) for t in tasks]


@router.get("/{task_id}")
def get_task(workspace_id: str, task_id: str,
             user: User = Depends(security.get_current_user),
             db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    task = db.query(Task).filter(Task.id == task_id, Task.tenant_id == workspace_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return _task_out(task, db)


@router.get("/{task_id}/executions")
def task_executions(workspace_id: str, task_id: str,
                    user: User = Depends(security.get_current_user),
                    db: Session = Depends(get_db)):
    """Verified executions produced by approving this task's actions."""
    security.require_membership(workspace_id, user, db)
    rows = (db.query(ExecutionRecord)
            .filter(ExecutionRecord.tenant_id == workspace_id,
                    ExecutionRecord.task_id == task_id)
            .order_by(ExecutionRecord.created_at).all())
    return [{"id": r.id, "action": r.action, "status": r.status,
             "delivery": r.delivery, "artefact_path": r.artefact_path,
             "artefact_kind": r.artefact_kind, "verified": r.verified,
             "detail": r.detail, "created_at": r.created_at.isoformat()}
            for r in rows]
