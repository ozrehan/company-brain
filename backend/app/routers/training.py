"""Training Centre API — Phase 5 (full).

datasets -> versioned, cleaned, PII-flagged/redacted, quality report +
schema detection -> customer approval -> training job (local adapter /
cloud fine-tune definition / HF LoRA definition) -> evaluation
(accuracy, macro-F1, per-label, RAG recall@k) -> deployment approval
gate -> deploy / A-B -> drift monitoring -> rollback.
Also: data export, dataset deletion (artefacts + embeddings removed),
consent flag (default OFF, enforced), job history, run tracking.
"""
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import security, training
from app.audit import audit
from app.database import get_db
from app.models import (
    ABTest, Dataset, DatasetVersion, DriftAlert, TrainingJob, TrainingRun, User,
)
from app.schemas import ABCompleteIn, ABTestIn, DatasetIn, RetentionIn, TrainingJobIn

router = APIRouter(prefix="/workspaces/{workspace_id}/training", tags=["training"])


def _ds_out(d: Dataset, db: Session):
    vers = (db.query(DatasetVersion).filter(DatasetVersion.dataset_id == d.id)
            .order_by(DatasetVersion.version).all())
    return {"id": d.id, "name": d.name, "description": d.description,
            "consent_given": d.consent_given,
            "retention_days": d.retention_days, "pii_redact": d.pii_redact,
            "source_document_ids": d.source_document_ids,
            "versions": [{"id": v.id, "version": v.version, "status": v.status,
                          "example_count": v.example_count,
                          "dedup_removed": v.dedup_removed,
                          "pii_flagged": v.pii_flagged, "pii_types": v.pii_types,
                          "quality_report": v.quality_report or {},
                          "schema": v.schema or {},
                          "created_at": v.created_at.isoformat()} for v in vers]}


@router.post("/datasets", status_code=201)
def create_dataset(workspace_id: str, data: DatasetIn,
                   user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    ds = Dataset(tenant_id=workspace_id, name=data.name, description=data.description,
                 source_document_ids=data.source_document_ids,
                 consent_given=data.consent_given,
                 retention_days=data.retention_days, pii_redact=data.pii_redact,
                 created_by=user.id)
    db.add(ds)
    db.commit()
    ver = training.build_version(db, workspace_id, ds, examples=data.examples)
    audit(db, "training.dataset_created", tenant_id=workspace_id, user_id=user.id,
          detail={"dataset_id": ds.id, "version": ver.version,
                  "examples": ver.example_count})
    return _ds_out(ds, db)


@router.get("/datasets")
def list_datasets(workspace_id: str, user: User = Depends(security.get_current_user),
                  db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return [_ds_out(d, db) for d in
            db.query(Dataset).filter(Dataset.tenant_id == workspace_id).all()]


@router.get("/datasets/{dataset_id}/export")
def export_dataset(workspace_id: str, dataset_id: str,
                   user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    """Data export: the company can take its data out at any time."""
    security.require_membership(workspace_id, user, db)
    ds = db.query(Dataset).filter(Dataset.id == dataset_id,
                                  Dataset.tenant_id == workspace_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found")
    vers = db.query(DatasetVersion).filter(DatasetVersion.dataset_id == ds.id).all()
    return {"dataset": {"id": ds.id, "name": ds.name, "consent_given": ds.consent_given,
                        "retention_days": ds.retention_days},
            "versions": [{"version": v.version, "status": v.status,
                          "quality_report": v.quality_report or {},
                          "schema": v.schema or {},
                          "examples": v.examples} for v in vers]}


@router.delete("/datasets/{dataset_id}")
def delete_dataset(workspace_id: str, dataset_id: str,
                   user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    ds = db.query(Dataset).filter(Dataset.id == dataset_id,
                                  Dataset.tenant_id == workspace_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found")
    counts = training.delete_dataset_data(db, ds)
    db.delete(ds)
    db.commit()
    audit(db, "training.dataset_deleted", tenant_id=workspace_id, user_id=user.id,
          detail={"dataset_id": dataset_id, **counts})
    return {"deleted": dataset_id, **counts}


@router.post("/datasets/{dataset_id}/retention")
def set_retention(workspace_id: str, dataset_id: str, data: RetentionIn,
                  user: User = Depends(security.get_current_user),
                  db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    ds = db.query(Dataset).filter(Dataset.id == dataset_id,
                                  Dataset.tenant_id == workspace_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found")
    ds.retention_days = data.retention_days
    db.commit()
    return {"id": ds.id, "retention_days": ds.retention_days}


@router.post("/datasets/{dataset_id}/versions/{version_id}/approve")
def approve_version(workspace_id: str, dataset_id: str, version_id: str,
                    user: User = Depends(security.get_current_user),
                    db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    ver = db.query(DatasetVersion).filter(
        DatasetVersion.id == version_id, DatasetVersion.tenant_id == workspace_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    if ver.status != "awaiting_approval":
        raise HTTPException(status_code=400, detail=f"Version is {ver.status}")
    ver.status = "approved"
    ver.approved_by = user.id
    db.commit()
    audit(db, "training.version_approved", tenant_id=workspace_id, user_id=user.id,
          detail={"version_id": version_id})
    return {"id": ver.id, "status": ver.status}


@router.post("/datasets/{dataset_id}/versions/{version_id}/reject")
def reject_version(workspace_id: str, dataset_id: str, version_id: str,
                    user: User = Depends(security.get_current_user),
                    db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    ver = db.query(DatasetVersion).filter(
        DatasetVersion.id == version_id, DatasetVersion.tenant_id == workspace_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    ver.status = "rejected"
    db.commit()
    return {"id": ver.id, "status": ver.status}


@router.post("/datasets/{dataset_id}/check-drift")
def check_drift(workspace_id: str, dataset_id: str,
                user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    ds = db.query(Dataset).filter(Dataset.id == dataset_id,
                                  Dataset.tenant_id == workspace_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found")
    alerts = training.check_drift(db, workspace_id, dataset_id)
    return [{"id": a.id, "metric": a.metric, "delta": a.delta,
             "baseline_value": a.baseline_value, "current_value": a.current_value,
             "detail": a.detail} for a in alerts]


@router.get("/drift-alerts")
def list_drift(workspace_id: str, user: User = Depends(security.get_current_user),
               db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return [{"id": a.id, "dataset_id": a.dataset_id, "metric": a.metric,
             "delta": a.delta, "detail": a.detail,
             "created_at": a.created_at.isoformat()}
            for a in db.query(DriftAlert).filter(
                DriftAlert.tenant_id == workspace_id)
            .order_by(DriftAlert.created_at.desc()).all()]


def _job_out(j: TrainingJob):
    return {"id": j.id, "name": j.name, "job_type": j.job_type, "status": j.status,
            "dataset_version_id": j.dataset_version_id,
            "baseline_accuracy": j.baseline_accuracy,
            "adapter_accuracy": j.adapter_accuracy,
            "f1_score": j.f1_score, "per_label": j.per_label or {},
            "recall_at_k": j.recall_at_k or {},
            "progress": j.progress, "logs": j.logs or [],
            "deployment_status": j.deployment_status,
            "deployed_at": j.deployed_at.isoformat() if j.deployed_at else None,
            "cloud_provider": j.cloud_provider,
            "cloud_cost_estimate": j.cloud_cost_estimate,
            "eval_report": j.eval_report, "error": j.error,
            "artefact_path": j.artefact_path,
            "created_at": j.created_at.isoformat()}


@router.post("/jobs", status_code=201)
def create_job(workspace_id: str, data: TrainingJobIn,
               version_id: str,
               user: User = Depends(security.get_current_user),
               db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    ver = db.query(DatasetVersion).filter(
        DatasetVersion.id == version_id, DatasetVersion.tenant_id == workspace_id).first()
    if not ver:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    ds = db.query(Dataset).filter(Dataset.id == ver.dataset_id).first()
    # Consent gate: shared-model training needs explicit opt-in. The local
    # adapter is tenant-specific, but cloud / HF jobs could leave the
    # tenant — they are blocked outright without consent.
    if data.job_type in ("cloud_finetune", "hf_lora") and ds and not ds.consent_given:
        job = TrainingJob(tenant_id=workspace_id, dataset_version_id=ver.id,
                          name=data.name, job_type=data.job_type,
                          status="failed", created_by=user.id,
                          error="Consent required: the dataset's consent_given is "
                                "False. Enable training consent on the dataset before "
                                "any cloud / shared-model training job.")
        db.add(job)
        db.commit()
        return _job_out(job)
    if data.job_type == "cloud_finetune":
        job = TrainingJob(tenant_id=workspace_id, dataset_version_id=ver.id,
                          name=data.name, job_type="cloud_finetune",
                          created_by=user.id)
        db.add(job)
        db.commit()
        job = training.create_cloud_job(db, job, data.cloud_provider or "bedrock")
        audit(db, "training.job_run", tenant_id=workspace_id, user_id=user.id,
              detail={"job_id": job.id, "status": job.status})
        return _job_out(job)
    if data.job_type == "hf_lora":
        job = TrainingJob(tenant_id=workspace_id, dataset_version_id=ver.id,
                          name=data.name, job_type="hf_lora", created_by=user.id)
        db.add(job)
        db.commit()
        job = training.create_hf_lora_job(db, job)
        return _job_out(job)
    job = TrainingJob(tenant_id=workspace_id, dataset_version_id=ver.id,
                      name=data.name, job_type="local_adapter", created_by=user.id)
    db.add(job)
    db.commit()
    job = training.run_adapter_job(db, job)
    audit(db, "training.job_run", tenant_id=workspace_id, user_id=user.id,
          detail={"job_id": job.id, "status": job.status})
    return _job_out(job)


@router.get("/jobs")
def list_jobs(workspace_id: str, user: User = Depends(security.get_current_user),
              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return [_job_out(j) for j in db.query(TrainingJob)
            .filter(TrainingJob.tenant_id == workspace_id)
            .order_by(TrainingJob.created_at.desc()).all()]


@router.get("/jobs/{job_id}/runs")
def list_runs(workspace_id: str, job_id: str,
              user: User = Depends(security.get_current_user),
              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    job = db.query(TrainingJob).filter(
        TrainingJob.id == job_id, TrainingJob.tenant_id == workspace_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return [{"id": r.id, "run_name": r.run_name, "params": r.params,
             "metrics": r.metrics, "status": r.status,
             "created_at": r.created_at.isoformat()}
            for r in db.query(TrainingRun).filter(TrainingRun.job_id == job_id).all()]


@router.post("/jobs/{job_id}/request-deploy")
def request_deploy(workspace_id: str, job_id: str,
                   user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    job = db.query(TrainingJob).filter(
        TrainingJob.id == job_id, TrainingJob.tenant_id == workspace_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != "completed":
        raise HTTPException(status_code=400, detail=f"Job is {job.status}, not completed")
    job.deployment_status = "pending_approval"
    db.commit()
    return _job_out(job)


@router.post("/jobs/{job_id}/approve-deploy")
def approve_deploy(workspace_id: str, job_id: str,
                   user: User = Depends(security.get_current_user),
                   db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    job = db.query(TrainingJob).filter(
        TrainingJob.id == job_id, TrainingJob.tenant_id == workspace_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.deployment_status != "pending_approval":
        raise HTTPException(status_code=400, detail=f"Deployment is {job.deployment_status}")
    job.deployment_status = "approved"
    db.commit()
    audit(db, "training.deploy_approved", tenant_id=workspace_id, user_id=user.id,
          detail={"job_id": job.id})
    return _job_out(job)


@router.post("/jobs/{job_id}/reject-deploy")
def reject_deploy(workspace_id: str, job_id: str,
                  user: User = Depends(security.get_current_user),
                  db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    job = db.query(TrainingJob).filter(
        TrainingJob.id == job_id, TrainingJob.tenant_id == workspace_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    job.deployment_status = "rejected"
    db.commit()
    return _job_out(job)


@router.post("/jobs/{job_id}/deploy")
def deploy(workspace_id: str, job_id: str,
           user: User = Depends(security.get_current_user),
           db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    job = db.query(TrainingJob).filter(
        TrainingJob.id == job_id, TrainingJob.tenant_id == workspace_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    try:
        job = training.deploy_job(db, job)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit(db, "training.job_deployed", tenant_id=workspace_id, user_id=user.id,
          detail={"job_id": job.id})
    return _job_out(job)


@router.post("/jobs/{job_id}/rollback")
def rollback(workspace_id: str, job_id: str,
             user: User = Depends(security.get_current_user),
             db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    job = db.query(TrainingJob).filter(
        TrainingJob.id == job_id, TrainingJob.tenant_id == workspace_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    job.status = "rolled_back"
    db.commit()
    audit(db, "training.job_rolled_back", tenant_id=workspace_id, user_id=user.id,
          detail={"job_id": job.id})
    return _job_out(job)


def _ab_out(a: ABTest):
    return {"id": a.id, "job_a_id": a.job_a_id, "job_b_id": a.job_b_id,
            "traffic_split_b": a.traffic_split_b, "status": a.status,
            "winner_job_id": a.winner_job_id, "metrics": a.metrics or {},
            "created_at": a.created_at.isoformat()}


@router.post("/ab-tests", status_code=201)
def create_ab(workspace_id: str, data: ABTestIn,
              user: User = Depends(security.get_current_user),
              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    for jid in (data.job_a_id, data.job_b_id):
        j = db.query(TrainingJob).filter(
            TrainingJob.id == jid, TrainingJob.tenant_id == workspace_id).first()
        if not j:
            raise HTTPException(status_code=404, detail=f"Job {jid} not found")
        if j.status not in ("completed", "deployed"):
            raise HTTPException(status_code=400, detail=f"Job {jid} is {j.status}")
    ab = ABTest(tenant_id=workspace_id, job_a_id=data.job_a_id,
                job_b_id=data.job_b_id, traffic_split_b=data.traffic_split_b)
    db.add(ab)
    db.commit()
    return _ab_out(ab)


@router.get("/ab-tests")
def list_ab(workspace_id: str, user: User = Depends(security.get_current_user),
            db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    return [_ab_out(a) for a in db.query(ABTest).filter(
        ABTest.tenant_id == workspace_id).order_by(ABTest.created_at.desc()).all()]


@router.post("/ab-tests/{ab_id}/complete")
def complete_ab(workspace_id: str, ab_id: str, data: ABCompleteIn,
                user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    ab = db.query(ABTest).filter(
        ABTest.id == ab_id, ABTest.tenant_id == workspace_id).first()
    if not ab:
        raise HTTPException(status_code=404, detail="A/B test not found")
    if ab.status != "active":
        raise HTTPException(status_code=400, detail=f"A/B test is {ab.status}")
    if data.winner_job_id not in (ab.job_a_id, ab.job_b_id):
        raise HTTPException(status_code=400, detail="Winner must be A or B")
    winner = db.query(TrainingJob).filter(TrainingJob.id == data.winner_job_id).first()
    loser_id = ab.job_b_id if data.winner_job_id == ab.job_a_id else ab.job_a_id
    loser = db.query(TrainingJob).filter(TrainingJob.id == loser_id).first()
    # Winner must be deployable: completed -> deployed; already deployed stays.
    if winner.status == "completed":
        winner.deployment_status = "approved"
        db.commit()
        training.deploy_job(db, winner)
    if loser and loser.status == "deployed":
        loser.status = "rolled_back"
    ab.status = "completed"
    ab.winner_job_id = data.winner_job_id
    db.commit()
    audit(db, "training.ab_completed", tenant_id=workspace_id, user_id=user.id,
          detail={"ab_id": ab.id, "winner": data.winner_job_id})
    return _ab_out(ab)


@router.post("/ab-tests/{ab_id}/cancel")
def cancel_ab(workspace_id: str, ab_id: str,
              user: User = Depends(security.get_current_user),
              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    ab = db.query(ABTest).filter(
        ABTest.id == ab_id, ABTest.tenant_id == workspace_id).first()
    if not ab:
        raise HTTPException(status_code=404, detail="A/B test not found")
    ab.status = "cancelled"
    db.commit()
    return _ab_out(ab)
