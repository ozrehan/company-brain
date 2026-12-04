"""Decision Engine: every orchestrated choice is recorded with options,
evidence, decision, maker (agent vs human), confidence, risk and outcome.
High-risk decisions ALWAYS require human approval. Low-risk decisions may
be auto-approved only when the tenant's autonomy policy allows it.
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.audit import audit
from app.models import AutonomyPolicy, Decision


def get_policy(db: Session, tenant_id: str) -> AutonomyPolicy:
    policy = db.query(AutonomyPolicy).filter(AutonomyPolicy.tenant_id == tenant_id).first()
    if not policy:
        policy = AutonomyPolicy(tenant_id=tenant_id)
        db.add(policy)
        db.commit()
    return policy


def log_decision(db: Session, tenant_id: str, title: str, options: list,
                 evidence: list, decision: str, decided_by: str,
                 confidence: float | None, risk: str,
                 task_id: str | None = None) -> Decision:
    policy = get_policy(db, tenant_id)
    if risk == "high":
        status = "pending"
    elif risk == "medium":
        status = "auto_approved" if policy.auto_approve_medium_risk else "pending"
    else:
        status = "auto_approved" if policy.auto_approve_low_risk else "pending"
    dec = Decision(tenant_id=tenant_id, task_id=task_id, title=title,
                   options=options, evidence=evidence, decision=decision,
                   decided_by=decided_by, confidence=confidence, risk=risk,
                   status=status)
    db.add(dec)
    db.commit()
    audit(db, "decision.logged", tenant_id=tenant_id,
          detail={"decision_id": dec.id, "title": title, "risk": risk, "status": status})
    return dec


def decide(db: Session, decision: Decision, outcome: str, user_id: str) -> Decision:
    if decision.status not in ("pending",):
        raise ValueError(f"Decision already {decision.status}")
    decision.status = "approved" if outcome == "approve" else "rejected"
    decision.decided_by = f"human:{user_id}"
    decision.decided_at = datetime.now(timezone.utc)
    db.commit()
    audit(db, f"decision.{decision.status}", tenant_id=decision.tenant_id,
          user_id=user_id, detail={"decision_id": decision.id})
    return decision
