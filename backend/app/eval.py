"""Self-improvement / reliability metrics, computed from persisted data
(tasks, audit log, router decisions) — never from in-memory counters."""
from sqlalchemy.orm import Session

from app.models import (Alert, Approval, AuditLog, EvalRecommendation,
                       EvalRun, ExecutionRecord, Job, Monitor, Task, TaskStep)
from app.router import router_decisions


def metrics(db: Session, tenant_id: str) -> dict:
    tasks = db.query(Task).filter(Task.tenant_id == tenant_id).all()
    total = len(tasks)
    completed = sum(1 for t in tasks if t.status == "completed")
    failed = sum(1 for t in tasks if t.status == "failed")
    partial = sum(1 for t in tasks if t.status == "partially_completed")
    awaiting = sum(1 for t in tasks if t.status == "awaiting_approval")
    needs_info = sum(1 for t in tasks if t.status == "needs_info")
    blocked = sum(1 for t in tasks if t.status == "blocked_by_permissions")
    approvals = db.query(Approval).filter(Approval.tenant_id == tenant_id).all()
    jobs = db.query(Job).filter(Job.tenant_id == tenant_id).all()
    steps = (db.query(TaskStep).join(Task, TaskStep.task_id == Task.id)
             .filter(Task.tenant_id == tenant_id).all())
    durations = [s.duration_ms for s in steps if s.duration_ms is not None]
    retried = sum(1 for s in steps if (s.attempts or 0) > 1)
    executions = db.query(ExecutionRecord).filter(
        ExecutionRecord.tenant_id == tenant_id).all()
    return {
        "tasks_total": total,
        "tasks_completed": completed,
        "tasks_failed": failed,
        "tasks_partially_completed": partial,
        "tasks_awaiting_approval": awaiting,
        "tasks_needs_info": needs_info,
        "tasks_blocked_by_permissions": blocked,
        "task_success_rate": round(completed / total, 3) if total else None,
        "approvals_total": len(approvals),
        "approvals_pending": sum(1 for a in approvals if a.status == "pending"),
        "approvals_approved": sum(1 for a in approvals if a.status == "approved"),
        "audit_events": db.query(AuditLog).filter(AuditLog.tenant_id == tenant_id).count(),
        "router_decisions_recorded": len(router_decisions),
        "router_decisions_by_provider": {
            p: sum(1 for d in router_decisions if d["provider"] == p)
            for p in {d["provider"] for d in router_decisions}
        },
        # Phase 3 reliability
        "jobs_total": len(jobs),
        "jobs_done": sum(1 for j in jobs if j.status == "done"),
        "jobs_dead_letter": sum(1 for j in jobs if j.status == "dead_letter"),
        "jobs_queued": sum(1 for j in jobs if j.status == "queued"),
        "jobs_cancelled": sum(1 for j in jobs if j.status == "cancelled"),
        "avg_step_latency_ms": round(sum(durations) / len(durations), 1) if durations else None,
        "steps_total": len(steps),
        "steps_retried": retried,
        "retry_rate": round(retried / len(steps), 3) if steps else None,
        "executions_total": len(executions),
        "executions_verified": sum(1 for e in executions if e.verified),
        "executions_failed": sum(1 for e in executions if e.status == "failed"),
        "executions_blocked": sum(1 for e in executions if e.status == "blocked"),
        # Phase 6 autonomy
        "monitors_total": db.query(Monitor).filter(Monitor.tenant_id == tenant_id).count(),
        "monitors_enabled": db.query(Monitor).filter(
            Monitor.tenant_id == tenant_id, Monitor.enabled.is_(True)).count(),
        "alerts_open": db.query(Alert).filter(
            Alert.tenant_id == tenant_id, Alert.status == "open").count(),
        "alerts_total": db.query(Alert).filter(Alert.tenant_id == tenant_id).count(),
        "eval_runs_total": db.query(EvalRun).filter(
            EvalRun.tenant_id == tenant_id).count(),
        "eval_recommendations_open": db.query(EvalRecommendation).filter(
            EvalRecommendation.tenant_id == tenant_id,
            EvalRecommendation.status == "open").count(),
    }
