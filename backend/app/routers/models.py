from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import security
from app.database import get_db
from app.models import ModelConfig, User
from app.router import PROFILES, route, router_decisions
from app.schemas import ModelConfigIn

router = APIRouter(prefix="/workspaces/{workspace_id}/models", tags=["models"])


@router.get("")
def list_models(workspace_id: str, user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    from app.providers import get_provider

    rows = db.query(ModelConfig).filter(ModelConfig.tenant_id == workspace_id).all()
    providers = []
    for name, prof in PROFILES.items():
        p = get_provider(name)
        providers.append({"provider": name, "model": p.model,
                          "configured": p.is_configured(), "profile": prof})
    from app.models import RouterDecision as RD
    db_decisions = [{"task_type": d.task_type, "provider": d.provider,
                     "reason": d.reason, "model": d.model,
                     "est_cost": d.est_cost, "est_latency_ms": d.est_latency_ms}
                    for d in db.query(RD).filter(RD.tenant_id == workspace_id)
                    .order_by(RD.created_at.desc()).limit(20).all()]
    return {"providers": providers,
            "configs": [{"id": c.id, "provider": c.provider, "model_name": c.model_name,
                         "task_type": c.task_type, "enabled": c.enabled} for c in rows],
            "recent_router_decisions": (db_decisions or router_decisions[-20:])}


@router.post("/route")
def route_preview(workspace_id: str, payload: dict,
                  user: User = Depends(security.get_current_user),
                  db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    r = route(task_type=payload.get("task_type", "qa"),
              complexity=int(payload.get("complexity", 2)),
              sensitivity=payload.get("sensitivity", "internal"),
              context_tokens=int(payload.get("context_tokens", 1000)))
    return {"provider": r.provider, "model": r.model, "reason": r.reason,
            "fallback": r.fallback, "est_cost": r.est_cost,
            "est_latency_ms": r.est_latency_ms}


@router.post("/configs", status_code=201)
def save_config(workspace_id: str, data: ModelConfigIn,
                user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    cfg = ModelConfig(tenant_id=workspace_id, provider=data.provider,
                      model_name=data.model_name, task_type=data.task_type,
                      enabled=data.enabled)
    db.add(cfg)
    db.commit()
    return {"id": cfg.id, "provider": cfg.provider, "model_name": cfg.model_name}


@router.get("/catalog")
def model_catalog(workspace_id: str, user: User = Depends(security.get_current_user),
                  db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    from app.embeddings import embedding_info
    from app.providers import MODEL_CATALOG, get_provider
    out = []
    for entry in MODEL_CATALOG:
        p = get_provider(entry["provider"])
        out.append({**entry, "provider_configured": p.is_configured()})
    out.append({"family": "Embeddings (retrieval)", "provider": "local",
                "status": "available", **embedding_info(),
                "note": "Embedding backend actually active on this machine: "
                        + embedding_info()["note"]})
    return out


@router.post("/eval/run")
def run_eval(workspace_id: str, user: User = Depends(security.get_current_user),
             db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    from app.router import run_router_eval
    return {"results": run_router_eval(db, workspace_id)}


@router.get("/eval/runs")
def list_eval_runs(workspace_id: str, user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    from app.models import EvalRun
    rows = (db.query(EvalRun).filter(EvalRun.tenant_id == workspace_id)
            .order_by(EvalRun.created_at.desc()).limit(50).all())
    return [{"task_type": r.task_type, "provider": r.provider, "model": r.model,
             "accuracy": r.accuracy, "latency_ms": r.latency_ms,
             "est_cost": r.est_cost, "status": r.status, "detail": r.detail,
             "created_at": r.created_at.isoformat()} for r in rows]
