"""Background workers (Phase 3).

Two paths share the same persistent Job table, so a queued job survives
an app restart either way:

1. In-process worker (the path that runs + is tested HERE): a daemon
   thread polls the jobs table, claims queued jobs whose next_run_at has
   passed, runs them, retries with exponential backoff, and moves
   exhausted jobs to dead_letter. No Redis/Docker needed.
2. Celery worker (prod path, app/celery_app.py): same handler function,
   Redis broker. Wired and importable here, but no Redis server exists on
   this VM, so Celery is NOT the tested path — see ARCHITECTURE.md.

APScheduler (app/scheduler.py) enqueues scheduled checks as jobs.
"""
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.audit import audit
from app.config import settings
from app.database import SessionLocal
from app.models import Job, Task, TrainingJob

_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop = threading.Event()


def enqueue_job(db: Session, tenant_id: str, kind: str, payload: dict,
                ref_id: str | None = None, user_id: str | None = None,
                idempotency_key: str | None = None,
                max_retries: int | None = None) -> Job:
    """Idempotent enqueue: a duplicate idempotency_key returns the
    original job and never runs twice."""
    if idempotency_key:
        existing = db.query(Job).filter(
            Job.tenant_id == tenant_id,
            Job.idempotency_key == idempotency_key).first()
        if existing:
            return existing
    job = Job(tenant_id=tenant_id, kind=kind, payload=payload or {},
              ref_id=ref_id, created_by=user_id,
              idempotency_key=idempotency_key,
              max_retries=max_retries if max_retries is not None
                          else settings.WORKER_MAX_RETRIES)
    db.add(job)
    db.commit()
    return job


def run_job_once(db: Session, job: Job) -> Job:
    """Execute one job synchronously (used by the worker loop, the Celery
    task, and tests). Retries are scheduled, not raised: a failed attempt
    re-queues with backoff; exhaustion -> dead_letter."""
    job.status = "running"
    job.attempts += 1
    job.started_at = datetime.now(timezone.utc)
    db.commit()
    try:
        result = _dispatch(db, job)
        job.status = "done"
        job.result = result if isinstance(result, dict) else {"result": result}
        job.finished_at = datetime.now(timezone.utc)
    except Exception as exc:  # noqa: BLE001
        job.error = str(exc)[:1000]
        if job.attempts > job.max_retries:
            job.status = "dead_letter"
            job.finished_at = datetime.now(timezone.utc)
        else:
            job.status = "queued"
            backoff = 2 ** job.attempts
            job.next_run_at = datetime.now(timezone.utc) + timedelta(seconds=backoff)
    db.commit()
    return job


def _dispatch(db: Session, job: Job) -> dict:
    kind, p = job.kind, job.payload or {}
    if kind == "task_run":
        from app import orchestrator
        task_id = p.get("task_id") or job.ref_id
        task = db.query(Task).filter(Task.id == task_id,
                                     Task.tenant_id == job.tenant_id).first()
        if not task:
            raise ValueError("Task not found for job")
        task = orchestrator.run_task(db, task)
        return {"task_id": task.id, "status": task.status}
    if kind == "reindex":
        from app import embeddings as emb
        n = emb.index_missing_chunks(db, job.tenant_id)
        return {"chunks_indexed": n}
    if kind == "training":
        from app import training
        tj = db.query(TrainingJob).filter(TrainingJob.id == job.ref_id).first()
        if not tj:
            raise ValueError("Training job not found")
        tj = training.run_adapter_job(db, tj)
        if tj.status == "failed":
            raise ValueError(tj.error or "Training job failed")
        return {"training_job_id": tj.id, "status": tj.status,
                "adapter_accuracy": tj.adapter_accuracy}
    if kind == "scheduled_check":
        from app import memory, retrieval
        results = retrieval.search(db, job.tenant_id, "retention churn", top_k=3)
        memory.record_fact(db, job.tenant_id, kind="workflow",
                           content="Scheduled retention check ran: "
                                   f"{len(results)} relevant chunks found.",
                           source_type="job", source_id=job.id, confidence=0.8)
        return {"check": p.get("check", "retention"), "chunks_found": len(results)}
    if kind == "integration_sync":
        from app import connectors as conn_mod
        return conn_mod.sync_integration(db, job.tenant_id, job.created_by or "system",
                                         p.get("provider", ""))
    if kind == "monitor_run":
        from app import autonomy as aut
        from app.models import Monitor
        if p.get("monitor_id"):
            mon = db.query(Monitor).filter(Monitor.id == p["monitor_id"],
                                           Monitor.tenant_id == job.tenant_id).first()
            if not mon:
                raise ValueError("Monitor not found")
            return aut.run_monitor(db, job.tenant_id, mon, job.created_by or "system")
        return {"results": aut.run_all_monitors(db, job.tenant_id, job.created_by or "system")}
    if kind == "eval_loop":
        from app import autonomy as aut
        return aut.run_eval_loop(db, job.tenant_id)
    if kind == "workflow_run":
        from app import autonomy as aut
        out = aut.run_workflow(db, job.tenant_id, job.created_by or "system",
                               p.get("template", ""), p.get("objective"))
        return {"parent_task_id": out["parent"].id, "status": out["parent"].status,
                "children": len(out["children"])}
    if kind == "export":
        from app import executor
        path = executor.export_data(db, job.tenant_id, p.get("format", "csv"))
        return {"artefact_path": path}
    raise ValueError(f"Unknown job kind: {kind}")


def _loop():
    while not _stop.is_set():
        try:
            db = SessionLocal()
            try:
                now = datetime.now(timezone.utc)
                job = (db.query(Job).filter(Job.status == "queued")
                       .filter((Job.next_run_at.is_(None)) | (Job.next_run_at <= now))
                       .order_by(Job.created_at).first())
                if job is None:
                    continue
                # Claim it inside this session, then run it.
                run_job_once(db, job)
            finally:
                db.close()
        except Exception:
            pass  # worker must never die on a bad job / transient DB error
        time.sleep(settings.WORKER_POLL_SECONDS)


def ensure_worker_started() -> bool:
    """Start the in-process worker thread (idempotent). Returns True if
    this call started it."""
    global _thread
    with _lock:
        if _thread is not None and _thread.is_alive():
            return False
        _stop.clear()
        _thread = threading.Thread(target=_loop, daemon=True, name="company-brain-worker")
        _thread.start()
        return True


def stop_worker() -> None:
    global _thread
    _stop.set()
    if _thread is not None:
        _thread.join(timeout=2)
        _thread = None


def worker_health() -> dict:
    return {"worker": "in-process",
            "running": _thread is not None and _thread.is_alive(),
            "poll_seconds": settings.WORKER_POLL_SECONDS,
            "celery_available": _celery_available(),
            "redis_configured": bool(settings.REDIS_URL)}


def _celery_available() -> bool:
    try:
        import celery  # noqa: F401
        return True
    except Exception:
        return False
