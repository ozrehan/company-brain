"""Scheduled checks (Phase 3, APScheduler).

APScheduler enqueues jobs into the same persistent Job table the worker
consumes — the scheduler never executes work itself, so a missed tick is
just a queued job, not lost work. Started lazily via ensure_started();
in tests it is never auto-started.
"""
import threading

from app.database import SessionLocal

_lock = threading.Lock()
_scheduler = None


def ensure_started() -> bool:
    global _scheduler
    with _lock:
        if _scheduler is not None:
            return False
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
        except Exception:
            return False
        sched = BackgroundScheduler()
        sched.add_job(_enqueue_retention_checks, "interval", hours=1,
                      id="retention-check", replace_existing=True)
        sched.add_job(_enqueue_integration_syncs, "interval", hours=1,
                      id="integration-sync", replace_existing=True)
        sched.add_job(_enqueue_monitors, "interval", hours=1,
                      id="monitors", replace_existing=True)
        sched.add_job(_enqueue_eval_loop, "interval", hours=24,
                      id="eval-loop", replace_existing=True)
        sched.start()
        _scheduler = sched
        return True


def _enqueue_integration_syncs():
    """Phase 4: hourly incremental sync for every connected integration.
    Enqueues a persistent job per provider; the worker does the sync."""
    from datetime import datetime, timezone

    from app.models import Integration
    from app.worker import enqueue_job
    db = SessionLocal()
    try:
        hour = datetime.now(timezone.utc).strftime("%Y%m%d%H")
        for row in db.query(Integration).filter(Integration.status == "connected").all():
            enqueue_job(db, row.tenant_id, "integration_sync",
                        {"provider": row.provider},
                        idempotency_key=f"sync-{row.tenant_id}-{row.provider}-{hour}")
    finally:
        db.close()


def _enqueue_retention_checks():
    from app.models import Workspace
    from app.worker import enqueue_job
    db = SessionLocal()
    try:
        for ws in db.query(Workspace).all():
            enqueue_job(db, ws.id, "scheduled_check",
                        {"check": "retention"},
                        idempotency_key=f"retention-{ws.id}")
    finally:
        db.close()


def _enqueue_monitors():
    """Phase 6: hourly run of every enabled monitor, as persistent jobs."""
    from datetime import datetime, timezone

    from app.models import Monitor
    from app.worker import enqueue_job
    db = SessionLocal()
    try:
        for mon in db.query(Monitor).filter(Monitor.enabled.is_(True)).all():
            enqueue_job(db, mon.tenant_id, "monitor_run",
                        {"monitor_id": mon.id},
                        idempotency_key=f"monitor-{mon.id}-"
                                        f"{datetime.now(timezone.utc).strftime('%Y%m%d%H')}")
    finally:
        db.close()


def _enqueue_eval_loop():
    """Phase 6: daily continuous-evaluation loop, as persistent jobs."""
    from datetime import datetime, timezone

    from app.models import Workspace
    from app.worker import enqueue_job
    db = SessionLocal()
    try:
        for ws in db.query(Workspace).all():
            enqueue_job(db, ws.id, "eval_loop", {},
                        idempotency_key=f"eval-{ws.id}-"
                                        f"{datetime.now(timezone.utc).strftime('%Y%m%d')}")
    finally:
        db.close()


def stop():
    global _scheduler
    with _lock:
        if _scheduler is not None:
            _scheduler.shutdown(wait=False)
            _scheduler = None
