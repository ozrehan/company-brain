import os
import time

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def test_job_idempotency_key_returns_original(client):
    from app.database import SessionLocal
    from app import worker
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    db = SessionLocal()
    try:
        j1 = worker.enqueue_job(db, ws["id"], "scheduled_check", {"check": "retention"},
                                idempotency_key="dup-1")
        j2 = worker.enqueue_job(db, ws["id"], "scheduled_check", {"check": "retention"},
                                idempotency_key="dup-1")
        assert j1.id == j2.id
        assert db.query(worker.Job).filter(
            worker.Job.idempotency_key == "dup-1").count() == 1
    finally:
        db.close()


def test_run_job_once_retries_then_dead_letter(client):
    from app.database import SessionLocal
    from app import worker
    from app.models import Job
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    db = SessionLocal()
    try:
        job = worker.enqueue_job(db, ws["id"], "bogus_kind", {}, max_retries=1)
        job = worker.run_job_once(db, job)
        assert job.status == "queued"  # first failure re-queues with backoff
        assert job.attempts == 1
        job.next_run_at = None
        db.commit()
        job = worker.run_job_once(db, job)
        assert job.status == "dead_letter"  # retries exhausted -> DLQ
        assert job.error
    finally:
        db.close()


def test_cancel_job(client):
    from app.database import SessionLocal
    from app import worker
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    db = SessionLocal()
    try:
        job = worker.enqueue_job(db, ws["id"], "scheduled_check", {"check": "retention"})
        job_id = job.id
    finally:
        db.close()
    r = client.post(f"/api/v1/workspaces/{ws['id']}/jobs/{job_id}/cancel",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    r = client.get(f"/api/v1/workspaces/{ws['id']}/jobs/{job_id}",
                   headers=auth_headers(u["access_token"]))
    assert r.json()["status"] == "cancelled"


def test_async_task_runs_in_worker(client):
    from app import worker
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"],
           os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    try:
        r = client.post(f"/api/v1/workspaces/{ws['id']}/tasks/async",
                        json={"objective": "Find out why customer retention dropped this month"},
                        headers=auth_headers(u["access_token"]))
        assert r.status_code == 202, r.text
        task_id = r.json()["task"]["id"]
        assert r.json()["job"] is not None
        # Poll until the background worker finishes it.
        done = None
        for _ in range(40):
            rr = client.get(f"/api/v1/workspaces/{ws['id']}/tasks/{task_id}",
                            headers=auth_headers(u["access_token"]))
            if rr.json()["status"] in ("completed", "failed", "partially_completed",
                                       "awaiting_approval", "needs_info"):
                done = rr.json()
                break
            time.sleep(0.25)
        assert done is not None, "async task never finished"
        assert done["status"] == "completed"
        assert all(s["status"] == "done" for s in done["steps"])
        # The job record itself is inspectable.
        jobs = client.get(f"/api/v1/workspaces/{ws['id']}/jobs",
                          headers=auth_headers(u["access_token"])).json()
        assert any(j["kind"] == "task_run" and j["status"] == "done" for j in jobs)
    finally:
        worker.stop_worker()


def test_workers_health(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.get(f"/api/v1/workspaces/{ws['id']}/admin/workers/health",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert r.json()["worker"] == "in-process"
    assert "celery_available" in r.json()
