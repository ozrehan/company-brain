"""Phase 6 API: cross-department workflows, monitors, alerts, KPIs,
continuous evaluation, agent challenge, governed autonomy."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import autonomy, decisions, security
from app.database import get_db
from app.models import (Alert, EvalRecommendation, EvalRun, Monitor, Task,
                        User)

router = APIRouter(prefix="/workspaces/{workspace_id}/autonomy", tags=["autonomy"])


def _task_out(t: Task):
    return {"id": t.id, "title": t.title, "objective": t.objective,
            "status": t.status, "workflow_template": t.workflow_template,
            "parent_task_id": t.parent_task_id, "result": t.result,
            "created_at": t.created_at.isoformat()}


@router.get("/workflows")
def list_workflows(workspace_id: str, user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return [{"template": k, "title": v["title"],
             "departments": [a for a, _ in v["steps"]]}
            for k, v in autonomy.WORKFLOW_TEMPLATES.items()]


@router.post("/workflows/run", status_code=201)
def run_workflow_endpoint(workspace_id: str, payload: dict,
                          user: User = Depends(security.get_current_user),
                          db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    template = payload.get("template", "")
    if template not in autonomy.WORKFLOW_TEMPLATES:
        raise HTTPException(status_code=400, detail=f"Unknown workflow template: {template}")
    try:
        out = autonomy.run_workflow(db, workspace_id, user.id, template,
                                    payload.get("objective"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"parent": _task_out(out["parent"]),
            "children": [_task_out(c) for c in out["children"]],
            "autonomy": out["autonomy"]}


@router.get("/workflows/runs")
def list_workflow_runs(workspace_id: str, user: User = Depends(security.get_current_user),
                       db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    rows = (db.query(Task).filter(Task.tenant_id == workspace_id,
                                  Task.workflow_template.isnot(None),
                                  Task.parent_task_id.is_(None))
            .order_by(Task.created_at.desc()).limit(20).all())
    out = []
    for t in rows:
        kids = (db.query(Task).filter(Task.parent_task_id == t.id)
                .order_by(Task.created_at).all())
        out.append({"parent": _task_out(t), "children": [_task_out(k) for k in kids]})
    return out


# ------------------------------------------------------------------ KPIs ----

@router.get("/analytics/kpis")
def kpis(workspace_id: str, user: User = Depends(security.get_current_user),
         db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return autonomy.compute_kpis(db, workspace_id)


# -------------------------------------------------------------- monitors ----

@router.get("/monitors")
def list_monitors(workspace_id: str, user: User = Depends(security.get_current_user),
                  db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    rows = (db.query(Monitor).filter(Monitor.tenant_id == workspace_id)
            .order_by(Monitor.created_at.desc()).all())
    return [{"id": m.id, "name": m.name, "kind": m.kind, "threshold": m.threshold,
             "config": m.config or {}, "enabled": m.enabled,
             "last_run_at": m.last_run_at.isoformat() if m.last_run_at else None,
             "last_value": m.last_value} for m in rows]


@router.post("/monitors", status_code=201)
def create_monitor(workspace_id: str, payload: dict,
                   user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    kind = payload.get("kind", "")
    if kind not in ("retention", "doc_change", "integration_health", "cost"):
        raise HTTPException(status_code=400, detail=f"Unknown monitor kind: {kind}")
    m = Monitor(tenant_id=workspace_id, name=payload.get("name") or f"{kind} monitor",
                kind=kind, threshold=payload.get("threshold"),
                config=payload.get("config") or {}, created_by=user.id)
    db.add(m)
    db.commit()
    return {"id": m.id, "name": m.name, "kind": m.kind, "threshold": m.threshold,
            "enabled": m.enabled}


@router.post("/monitors/{monitor_id}/run")
def run_monitor_endpoint(workspace_id: str, monitor_id: str,
                         user: User = Depends(security.get_current_user),
                         db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    m = db.query(Monitor).filter(Monitor.id == monitor_id,
                                 Monitor.tenant_id == workspace_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Monitor not found")
    return autonomy.run_monitor(db, workspace_id, m, user.id)


@router.post("/monitors/run-all")
def run_all_monitors_endpoint(workspace_id: str,
                              user: User = Depends(security.get_current_user),
                              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return {"results": autonomy.run_all_monitors(db, workspace_id, user.id)}


@router.get("/alerts")
def list_alerts(workspace_id: str, user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    rows = (db.query(Alert).filter(Alert.tenant_id == workspace_id)
            .order_by(Alert.created_at.desc()).limit(50).all())
    return [{"id": a.id, "kind": a.kind, "message": a.message,
             "evidence": a.evidence or {}, "task_id": a.task_id,
             "status": a.status, "created_at": a.created_at.isoformat()} for a in rows]


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(workspace_id: str, alert_id: str,
                      user: User = Depends(security.get_current_user),
                      db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    a = db.query(Alert).filter(Alert.id == alert_id,
                               Alert.tenant_id == workspace_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Alert not found")
    a.status = "acknowledged"
    db.commit()
    return {"id": a.id, "status": a.status}


# ----------------------------------------------------------- eval loop ------

@router.post("/eval/run")
def run_eval_endpoint(workspace_id: str, user: User = Depends(security.get_current_user),
                      db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return autonomy.run_eval_loop(db, workspace_id)


@router.get("/eval/history")
def eval_history(workspace_id: str, user: User = Depends(security.get_current_user),
                 db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    runs = (db.query(EvalRun).filter(EvalRun.tenant_id == workspace_id)
            .order_by(EvalRun.created_at.desc()).limit(50).all())
    recs = (db.query(EvalRecommendation).filter(
        EvalRecommendation.tenant_id == workspace_id)
        .order_by(EvalRecommendation.created_at.desc()).limit(50).all())
    return {"eval_runs": [{"id": r.id, "task_type": r.task_type, "provider": r.provider,
                           "model": r.model, "accuracy": r.accuracy,
                           "latency_ms": r.latency_ms, "status": r.status,
                           "created_at": r.created_at.isoformat()} for r in runs],
            "recommendations": [{"id": r.id, "kind": r.kind, "metric_name": r.metric_name,
                                 "baseline_value": r.baseline_value,
                                 "current_value": r.current_value,
                                 "detail": r.detail, "status": r.status,
                                 "created_at": r.created_at.isoformat()} for r in recs]}


@router.post("/eval/recommendations/{rec_id}")
def decide_recommendation(workspace_id: str, rec_id: str, payload: dict,
                          user: User = Depends(security.get_current_user),
                          db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    rec = db.query(EvalRecommendation).filter(
        EvalRecommendation.id == rec_id,
        EvalRecommendation.tenant_id == workspace_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    decision = payload.get("decision", "")
    if decision not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="decision must be approve|reject")
    # Approval records the human decision. It does NOT apply the change:
    # applying a config change is a separate, explicit step.
    rec.status = "approved" if decision == "approve" else "rejected"
    db.commit()
    return {"id": rec.id, "status": rec.status,
            "note": "Recorded only. No production config was changed automatically."}


# ------------------------------------------------------------- challenge ----

@router.post("/challenge")
def challenge(workspace_id: str, payload: dict,
              user: User = Depends(security.get_current_user),
              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return autonomy.challenge_claims(db, workspace_id, payload.get("claims") or [],
                                     user.id)


# ------------------------------------------------- governed autonomy ----------

@router.post("/policy-check")
def policy_check(workspace_id: str, payload: dict,
                 user: User = Depends(security.get_current_user),
                 db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return autonomy.autonomy_check(db, workspace_id, payload.get("action", "workflow_summary"),
                                   payload.get("risk", "low"), user.id)


@router.get("/policy")
def policy_view(workspace_id: str, user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    p = decisions.get_policy(db, workspace_id)
    return {"auto_approve_low_risk": p.auto_approve_low_risk,
            "auto_approve_medium_risk": p.auto_approve_medium_risk,
            "allow_draft_email": p.allow_draft_email,
            "allow_external_send": p.allow_external_send,
            "max_agent_steps": p.max_agent_steps}
