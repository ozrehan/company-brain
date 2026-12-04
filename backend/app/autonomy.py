"""Phase 6 — Advanced Autonomy.

Cross-department workflows, proactive monitors, business KPIs, governed
autonomous operations, continuous evaluation, and agent challenge.

Everything here is computed from the tenant's own persisted data
(documents, CSVs, audit logs, router decisions, training jobs) — no fake
KPIs, no fake monitors, no fake evals. Empty data means an empty result
with an explicit note, never an invented number.
"""
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app import decisions, memory, retrieval, tools
from app.audit import audit
from app.models import (Alert, Approval, AuditLog, Chunk, Document, EvalRun,
                        EvalRecommendation, Integration, Job, Monitor, Task,
                        TrainingJob)
from app.router import run_router_eval

# ------------------------------------------------------------------ KPIs ----

_RETENTION_RE = re.compile(r"retention rate fell from\s*([0-9.]+)%.*?to\s*([0-9.]+)%", re.I | re.S)
_CHURN_RE = re.compile(r"churn rose from\s*([0-9.]+)%.*?to\s*([0-9.]+)%", re.I | re.S)


def _month_totals(rows: list[dict], amount_col: str, date_col: str) -> dict:
    """{YYYY-MM: total} from dated rows, for trend direction."""
    out: dict[str, float] = {}
    for r in rows:
        date = (r.get(date_col) or "")[:7]
        try:
            val = float(str(r.get(amount_col, "")).replace("$", "").replace(",", ""))
        except (TypeError, ValueError):
            continue
        if date:
            out[date] = out.get(date, 0.0) + val
    return out


def _trend(months: dict) -> str:
    keys = sorted(months)
    if len(keys) < 2:
        return "unknown"
    return "up" if months[keys[-1]] > months[keys[-2]] else (
        "down" if months[keys[-1]] < months[keys[-2]] else "flat")


def compute_kpis(db: Session, tenant_id: str) -> dict:
    """Real KPIs from ingested CSVs + memo text. Returns {"kpis": [...],
    "note": ...}; kpis is empty when the tenant has no usable data."""
    kpis: list[dict] = []
    docs = {d.filename: d for d in db.query(Document).filter(
        Document.tenant_id == tenant_id, Document.status != "deleted").all()}

    def _csv(name_kw: str):
        for fn, d in docs.items():
            if name_kw in fn.lower() and fn.lower().endswith(".csv"):
                try:
                    return tools.analyse_csv(db, tenant_id, d.id), d
                except Exception:
                    return None, d
        return None, None

    # Revenue / invoices (dated -> monthly trend).
    summary, doc = _csv("invoice")
    if summary and summary["row_count"]:
        amount_col = next((c for c in summary["columns"] if "amount" in c.lower()), None)
        date_col = next((c for c in summary["columns"] if "date" in c.lower()), None)
        trend = "unknown"
        if amount_col and date_col:
            _, _, rows = tools._csv_rows_for_document(db, tenant_id, doc.id)
            trend = _trend(_month_totals(rows, amount_col, date_col))
        kpis.append({"name": "revenue_total", "label": "Invoice revenue (total)",
                     "value": summary["totals"].get(amount_col) if amount_col else None,
                     "unit": "USD", "trend": trend, "source": doc.filename,
                     "rows": summary["row_count"]})
    # Pipeline value.
    summary, doc = _csv("pipeline")
    if summary and summary["row_count"]:
        amount_col = next((c for c in summary["columns"] if "amount" in c.lower()), None)
        stage_col = next((c for c in summary["columns"] if "stage" in c.lower()), None)
        kpis.append({"name": "pipeline_value", "label": "Sales pipeline value",
                     "value": summary["totals"].get(amount_col) if amount_col else None,
                     "unit": "USD", "trend": "unknown", "source": doc.filename,
                     "rows": summary["row_count"],
                     "by_stage": summary["top_values"].get(stage_col, {}) if stage_col else {}})
        closed = summary["top_values"].get(stage_col, {}).get("closed", 0) if stage_col else 0
        kpis.append({"name": "pipeline_closed_deals", "label": "Closed pipeline deals",
                     "value": closed, "unit": "deals", "trend": "unknown",
                     "source": doc.filename, "rows": summary["row_count"]})
    # Support tickets.
    summary, doc = _csv("ticket")
    if summary and summary["row_count"]:
        prio = next((c for c in summary["columns"] if "prior" in c.lower()), None)
        status_col = next((c for c in summary["columns"] if "status" in c.lower()), None)
        top = summary["top_values"]
        kpis.append({"name": "ticket_volume", "label": "Support tickets (total)",
                     "value": summary["row_count"], "unit": "tickets", "trend": "unknown",
                     "source": doc.filename, "rows": summary["row_count"]})
        kpis.append({"name": "open_tickets", "label": "Open tickets",
                     "value": top.get(status_col, {}).get("open", 0) if status_col else None,
                     "unit": "tickets", "trend": "unknown", "source": doc.filename,
                     "rows": summary["row_count"]})
        kpis.append({"name": "high_priority_tickets", "label": "High-priority tickets",
                     "value": sum(v for k, v in top.get(prio, {}).items()
                                  if k.lower() in ("high", "urgent", "critical"))
                     if prio else None,
                     "unit": "tickets", "trend": "unknown", "source": doc.filename,
                     "rows": summary["row_count"]})
    # Retention / churn from memo text.
    text = " ".join(c.text for c in db.query(Chunk).filter(
        Chunk.tenant_id == tenant_id).all())
    m = _RETENTION_RE.search(text)
    if m:
        kpis.append({"name": "retention_rate", "label": "Customer retention rate",
                     "value": float(m.group(2)), "unit": "%", "trend": "down",
                     "source": "retention memo", "rows": None,
                     "previous_value": float(m.group(1))})
    m = _CHURN_RE.search(text)
    if m:
        kpis.append({"name": "churn_rate", "label": "Monthly churn rate",
                     "value": float(m.group(2)), "unit": "%", "trend": "up",
                     "source": "retention memo", "rows": None,
                     "previous_value": float(m.group(1))})
    return {"kpis": kpis,
            "note": ("Computed from the tenant's own documents."
                     if kpis else "No usable data: upload invoice, pipeline, ticket "
                     "or retention documents to compute KPIs.")}


# -------------------------------------------------------------- monitors ----

def _create_alert_task(db: Session, tenant_id: str, user_id: str,
                       monitor: Monitor, message: str, evidence: dict) -> tuple[Alert, Task]:
    """A monitor trigger creates a real alert AND a real task, linked."""
    task = Task(tenant_id=tenant_id, title=f"Alert: {monitor.name}",
                objective=message, status="needs_info",
                needs_info_question=f"Monitor '{monitor.name}' triggered. "
                                    f"Review the evidence and decide the next action.",
                created_by=user_id or "system")
    db.add(task)
    db.flush()
    alert = Alert(tenant_id=tenant_id, monitor_id=monitor.id, kind=monitor.kind,
                  message=message, evidence=evidence, task_id=task.id)
    db.add(alert)
    db.commit()
    audit(db, "monitor.alert", tenant_id=tenant_id,
          detail={"monitor_id": monitor.id, "kind": monitor.kind, "task_id": task.id})
    return alert, task


def run_monitor(db: Session, tenant_id: str, monitor: Monitor,
                user_id: str = "system") -> dict:
    """Run one monitor. Returns {"triggered": bool, "value": ..., "alert_id": ...}.
    An open alert with the same message is never duplicated."""
    from app.models import RouterDecision

    value, triggered, message, evidence = None, False, "", {}
    if monitor.kind == "retention":
        text = " ".join(c.text for c in db.query(Chunk).filter(
            Chunk.tenant_id == tenant_id).all())
        m = _CHURN_RE.search(text)
        limit = monitor.threshold if monitor.threshold is not None else 3.0
        if m:
            value = float(m.group(2))
            if value > limit:
                triggered = True
                message = (f"Monthly churn is {value}% (was {m.group(1)}%), "
                           f"above the {limit}% threshold.")
                evidence = {"churn_now": value, "churn_before": float(m.group(1)),
                            "threshold": limit, "source": "retention memo"}
    elif monitor.kind == "doc_change":
        since = monitor.last_run_at or monitor.created_at
        new_docs = db.query(Document).filter(
            Document.tenant_id == tenant_id, Document.status != "deleted",
            Document.created_at > since).all()
        value = float(len(new_docs))
        if new_docs:
            triggered = True
            message = f"{len(new_docs)} new document(s) since the last check."
            evidence = {"documents": [d.filename for d in new_docs]}
    elif monitor.kind == "integration_health":
        bad = db.query(Integration).filter(
            Integration.tenant_id == tenant_id, Integration.status == "error").all()
        value = float(len(bad))
        if bad:
            triggered = True
            message = f"{len(bad)} integration(s) in error: {', '.join(b.provider for b in bad)}."
            evidence = {"providers": [b.provider for b in bad]}
    elif monitor.kind == "cost":
        rows = db.query(RouterDecision).filter(RouterDecision.tenant_id == tenant_id).all()
        value = round(sum(r.est_cost or 0.0 for r in rows), 4)
        limit = monitor.threshold if monitor.threshold is not None else 10.0
        if value > limit:
            triggered = True
            message = f"Estimated model spend ${value} exceeds the ${limit} budget."
            evidence = {"spend": value, "budget": limit,
                        "decisions": len(rows)}
    else:
        raise ValueError(f"Unknown monitor kind: {monitor.kind}")

    monitor.last_run_at = datetime.now(timezone.utc)
    monitor.last_value = value
    db.commit()
    alert_id = None
    if triggered:
        existing = db.query(Alert).filter(
            Alert.tenant_id == tenant_id, Alert.monitor_id == monitor.id,
            Alert.status == "open", Alert.message == message).first()
        if existing:
            alert_id = existing.id  # never duplicate an open alert
        else:
            alert, _task = _create_alert_task(db, tenant_id, user_id, monitor,
                                              message, evidence)
            alert_id = alert.id
    return {"triggered": triggered, "value": value, "alert_id": alert_id,
            "monitor_id": monitor.id}


def run_all_monitors(db: Session, tenant_id: str, user_id: str = "system") -> list[dict]:
    return [run_monitor(db, tenant_id, m, user_id)
            for m in db.query(Monitor).filter(Monitor.tenant_id == tenant_id,
                                              Monitor.enabled.is_(True)).all()]


# ----------------------------------------------------------- eval loop ------

def run_eval_loop(db: Session, tenant_id: str | None) -> dict:
    """Continuous evaluation: re-run the router eval harness, check the
    latest training F1 and any drift alerts, and record recommendations.
    Recommendations are recorded only — never auto-applied."""
    results = run_router_eval(db, tenant_id)
    accs = [r["accuracy"] for r in results if r["accuracy"] is not None]
    mean_acc = round(sum(accs) / len(accs), 3) if accs else None
    recs: list[EvalRecommendation] = []
    if mean_acc is not None and mean_acc < 0.8:
        recs.append(EvalRecommendation(
            tenant_id=tenant_id, kind="router", metric_name="router_mean_accuracy",
            baseline_value=0.8, current_value=mean_acc,
            detail=f"Router eval mean accuracy is {mean_acc} (< 0.80). "
                   "Re-run the eval after checking provider configuration; "
                   "do not change production routing until a human approves."))
    job = (db.query(TrainingJob).filter(TrainingJob.tenant_id == tenant_id,
                                        TrainingJob.status == "completed")
           .order_by(TrainingJob.created_at.desc()).first()) if tenant_id else None
    if job is not None and job.f1_score is not None and job.f1_score < 0.6:
        recs.append(EvalRecommendation(
            tenant_id=tenant_id, kind="retraining", metric_name="adapter_macro_f1",
            baseline_value=0.6, current_value=job.f1_score,
            detail=f"Deployed adapter macro-F1 is {job.f1_score} (< 0.60). "
                   "Retrain with more labelled examples before redeploying."))
    from app.models import DriftAlert
    drift = (db.query(DriftAlert).filter(DriftAlert.tenant_id == tenant_id).count()
             if tenant_id else 0)
    if drift:
        recs.append(EvalRecommendation(
            tenant_id=tenant_id, kind="drift", metric_name="drift_alerts",
            baseline_value=0.0, current_value=float(drift),
            detail=f"{drift} drift alert(s) are open. Review the dataset "
                   "versions behind them before training again."))
    for r in recs:
        db.add(r)
    db.commit()
    memory.record_fact(db, tenant_id or "system", kind="workflow",
                       content=f"Continuous eval ran: router mean accuracy "
                               f"{mean_acc}, {len(recs)} recommendation(s) recorded.",
                       source_type="eval_loop", source_id=None, confidence=0.9)
    return {"router_mean_accuracy": mean_acc, "eval_tasks": len(results),
            "recommendations": [{"id": r.id, "kind": r.kind, "detail": r.detail}
                                for r in recs]}


# ------------------------------------------------------------- challenge ----

def challenge_claims(db: Session, tenant_id: str, claims: list[dict],
                     user_id: str = "system") -> dict:
    """Second-agent challenge for high-stakes analysis: every claim must
    cite a document that actually exists in this tenant. Claims without
    evidence — or citing a document that does not exist — are flagged,
    never silently passed through."""
    doc_names = {d.filename for d in db.query(Document).filter(
        Document.tenant_id == tenant_id, Document.status != "deleted").all()}
    supported, flagged = [], []
    for claim in claims or []:
        text = str(claim.get("text", ""))
        cites = claim.get("citations") or []
        good = [c for c in cites if c.get("document_name") in doc_names]
        if good:
            supported.append({"text": text, "citations": good})
        else:
            flagged.append({"text": text,
                            "reason": ("No citations." if not cites else
                                       "Cited document(s) not found in this workspace: "
                                       + ", ".join(str(c.get("document_name"))
                                                   for c in cites))})
    decisions.log_decision(
        db, tenant_id, title="Agent challenge: unsupported-claim check",
        options=[{"claim": c["text"][:120]} for c in claims or []],
        evidence=[{"supported": len(supported)}, {"flagged": len(flagged)}],
        decision=(f"{len(supported)} claim(s) supported by citations; "
                  f"{len(flagged)} flagged as unsupported."),
        decided_by="agent:challenger", confidence=0.95, risk="medium")
    return {"supported": supported, "flagged": flagged,
            "verdict": ("All claims supported." if not flagged else
                        f"{len(flagged)} claim(s) flagged — do not present them as fact.")}


# ------------------------------------------------- governed autonomy ----------

def autonomy_check(db: Session, tenant_id: str, action: str, risk: str,
                   user_id: str) -> dict:
    """Enforce the tenant autonomy policy for one action. Low-risk actions
    auto-execute only when the policy allows; medium needs the policy flag;
    high always needs human approval (an Approval row is created)."""
    policy = decisions.get_policy(db, tenant_id)
    if risk == "high":
        mode = "approval_required"
    elif risk == "medium":
        mode = "auto" if policy.auto_approve_medium_risk else "approval_required"
    else:
        mode = "auto" if policy.auto_approve_low_risk else "approval_required"
    approval_id = None
    if mode == "approval_required":
        ap = Approval(tenant_id=tenant_id, action=action,
                      payload={"risk": risk, "policy_basis": "autonomy_policy"},
                      requested_by=user_id)
        db.add(ap)
        db.commit()
        approval_id = ap.id
    audit(db, "autonomy.check", tenant_id=tenant_id, user_id=user_id,
          detail={"action": action, "risk": risk, "mode": mode})
    return {"action": action, "risk": risk, "mode": mode,
            "approval_id": approval_id,
            "policy_basis": {"auto_approve_low_risk": policy.auto_approve_low_risk,
                             "auto_approve_medium_risk": policy.auto_approve_medium_risk}}


# ------------------------------------------------------------ workflows -----

WORKFLOW_TEMPLATES: dict[str, dict] = {
    "retention": {
        "title": "Retention drop — cross-department response",
        "steps": [
            ("data_analysis", "Analyse retention data: why did retention drop this month?"),
            ("support", "Support triage: review support tickets and response times"),
            ("sales", "Sales pipeline: check renewals and at-risk customers"),
            ("finance", "Finance: analyse revenue impact of the retention drop"),
            ("marketing", "Marketing: draft a win-back campaign for at-risk customers"),
            ("executive", "Executive summary: prioritise the retention problems and actions"),
        ],
    },
    "product_launch": {
        "title": "New product launch — cross-department plan",
        "steps": [
            ("research", "Research company knowledge: what is the new product?"),
            ("marketing", "Marketing: draft the launch campaign outline"),
            ("sales", "Sales pipeline: identify launch target customers"),
            ("finance", "Finance: analyse launch costs and expected revenue"),
            ("project_mgmt", "Project management: launch milestones and blockers"),
            ("executive", "Executive summary: prioritise launch actions"),
        ],
    },
    "quarterly_review": {
        "title": "Quarterly business review",
        "steps": [
            ("data_analysis", "Analyse quarterly data: revenue, retention and tickets"),
            ("finance", "Finance: analyse quarterly invoices and spend"),
            ("sales", "Sales pipeline: quarterly pipeline review"),
            ("support", "Support triage: quarterly ticket review"),
            ("executive", "Executive summary: quarterly priorities"),
        ],
    },
}


def run_workflow(db: Session, tenant_id: str, user_id: str,
                 template: str, objective: str | None = None) -> dict:
    """Run a cross-department workflow: one parent task, one child task
    per department (each executed by the orchestrator), a single verified
    outcome. Low-risk workflow actions follow the autonomy policy."""
    from app import orchestrator

    if template not in WORKFLOW_TEMPLATES:
        raise ValueError(f"Unknown workflow template: {template}")
    spec = WORKFLOW_TEMPLATES[template]
    parent = Task(tenant_id=tenant_id, title=spec["title"],
                  objective=objective or spec["title"],
                  status="running", workflow_template=template,
                  created_by=user_id)
    db.add(parent)
    db.commit()
    children = []
    for agent_id, step_objective in spec["steps"]:
        child = Task(tenant_id=tenant_id, title=f"{agent_id}: {step_objective[:70]}",
                     objective=step_objective, status="pending",
                     workflow_template=template, parent_task_id=parent.id,
                     plan=orchestrator.plan_task(step_objective),
                     created_by=user_id)
        db.add(child)
        db.commit()
        child = orchestrator.run_task(db, child)
        children.append(child)
    done = sum(1 for c in children if c.status == "completed")
    parent.status = "completed" if done == len(children) else "partially_completed"
    lines = []
    for agent_id, child in zip([s[0] for s in spec["steps"]], children):
        lines.append(f"- {agent_id} ({child.status}): "
                     f"{(child.result or '')[:300].replace(chr(10), ' ')}")
    parent.result = (f"Workflow '{spec['title']}' finished: {done}/{len(children)} "
                     f"department steps completed.\n" + "\n".join(lines))
    db.commit()
    # Governed autonomy: the workflow's executive summary is a low-risk
    # action — its mode (auto vs approval) follows the tenant policy.
    check = autonomy_check(db, tenant_id, "workflow_summary", "low", user_id)
    decisions.log_decision(
        db, tenant_id, title=f"Workflow completed: {spec['title']}",
        options=[{"agent_id": a, "status": c.status}
                 for a, c in zip([s[0] for s in spec["steps"]], children)],
        evidence=[{"child_task_id": c.id, "agent": a, "status": c.status}
                  for a, c in zip([s[0] for s in spec["steps"]], children)],
        decision=f"Workflow {parent.status}: {done}/{len(children)} steps completed "
                 f"(summary mode: {check['mode']}).",
        decided_by="agent:orchestrator", confidence=0.85, risk="low",
        task_id=parent.id)
    memory.record_fact(db, tenant_id, kind="workflow",
                       content=f"Workflow '{spec['title']}' finished with status "
                               f"{parent.status} ({done}/{len(children)} steps).",
                       source_type="task", source_id=parent.id, confidence=0.9)
    return {"parent": parent, "children": children, "autonomy": check}
