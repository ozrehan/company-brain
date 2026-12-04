"""Celery worker (Phase 3, production path).

Wired, importable, and sharing the same Job-table handler as the
in-process worker (app.worker.run_job_once). It is NOT the tested path
on this VM — there is no Redis server here, so `celery -A ... worker`
cannot connect. In prod (docker-compose, Redis service) it runs as:

    celery -A app.celery_app worker --loglevel=info

If Celery is not installed, CELERY_AVAILABLE is False and importing this
module still succeeds — the in-process worker is the fallback.
"""
from app.config import settings

CELERY_AVAILABLE = False
celery_app = None

try:
    from celery import Celery
    celery_app = Celery("company_brain",
                        broker=settings.CELERY_BROKER_URL,
                        backend=settings.REDIS_URL)
    celery_app.conf.update(task_serializer="json", result_serializer="json",
                           accept_content=["json"], timezone="UTC",
                           task_acks_late=True, worker_prefetch_multiplier=1)
    CELERY_AVAILABLE = True

    @celery_app.task(bind=True, max_retries=3, name="company_brain.run_job")
    def run_job_task(self, job_id: str):
        from app.database import SessionLocal
        from app.models import Job
        from app.worker import run_job_once
        db = SessionLocal()
        try:
            job = db.query(Job).filter(Job.id == job_id).first()
            if not job:
                return {"error": "job not found"}
            return run_job_once(db, job).status
        finally:
            db.close()
except Exception:  # noqa: BLE001 - Celery is optional here
    CELERY_AVAILABLE = False
    celery_app = None
