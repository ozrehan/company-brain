import os
import time

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def _task_body(client, ws_id, token, objective):
    r = client.post(f"/api/v1/workspaces/{ws_id}/tasks",
                    json={"objective": objective}, headers=auth_headers(token))
    assert r.status_code == 201, r.text
    return r.json()


def test_parallel_steps_both_complete_with_timeline(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"],
           os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    body = _task_body(client, ws["id"], u["access_token"],
                      "Find out why customer retention dropped this month")
    assert body["status"] == "completed"
    assert len(body["steps"]) == 2  # the parallel evidence group
    for s in body["steps"]:
        assert s["status"] == "done"
        assert s["duration_ms"] is not None and s["duration_ms"] >= 0
        assert s["started_at"] and s["finished_at"]
        assert s["checkpoint"].get("verified") is True


def test_resume_from_checkpoint_after_crash(client):
    """Simulate a worker dying mid-task: step 1 already done in the DB.
    Re-running must NOT re-execute step 1 — it resumes from the checkpoint."""
    from app.database import SessionLocal
    from app import orchestrator
    from app.models import Task, TaskStep
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"],
           os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    me = client.get("/api/v1/auth/me", headers=auth_headers(u["access_token"])).json()
    db = SessionLocal()
    try:
        plan = orchestrator.plan_task("Find out why customer retention dropped this month")
        task = Task(tenant_id=ws["id"], title="crashed task",
                    objective="Find out why customer retention dropped this month",
                    plan=plan, created_by=me["id"], status="running")
        db.add(task)
        db.commit()
        # Crash after step 1: a done checkpointed step already exists.
        first = plan[0]
        db.add(TaskStep(tenant_id=ws["id"], task_id=task.id,
                        agent_id=first["agent_id"], tool=first["tool"],
                        status="done", input_data=first["args"],
                        output_data={"results": [{"document_name": "acme_q3_retention_memo.txt",
                                                  "text": "retention fell"}]},
                        attempts=1, checkpoint={"step_key": orchestrator._step_key(first),
                                                "verified": True}))
        db.commit()
        task_id = task.id
    finally:
        db.close()
    db2 = SessionLocal()
    try:
        task = db2.query(Task).filter(Task.id == task_id).first()
        task = orchestrator.run_task(db2, task)
        assert task.status == "completed"
        steps = db2.query(TaskStep).filter(TaskStep.task_id == task_id).all()
        # Exactly one step per plan step — step 1 was not re-executed.
        assert len(steps) == len(plan), [ (s.agent_id, s.tool, s.status) for s in steps ]
    finally:
        db2.close()


def test_conflicting_write_is_blocked(client):
    """Two tasks writing different content to the same document filename:
    the second is blocked and escalated, never overwriting the first."""
    from app.database import SessionLocal
    from app import orchestrator
    from app.models import Task
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    me = client.get("/api/v1/auth/me", headers=auth_headers(u["access_token"])).json()

    def run_with_plan(content):
        db = SessionLocal()
        try:
            plan = [{"agent_id": "document_intelligence", "tool": "create_document",
                     "args": {"filename": "note.txt", "content": content},
                     "label": "Create note"}]
            task = Task(tenant_id=ws["id"], title="write note",
                        objective="Create a note document", plan=plan, created_by=me["id"])
            db.add(task)
            db.commit()
            task = orchestrator.run_task(db, task)
            return task.status, task.blocked_reason
        finally:
            db.close()

    s1, _ = run_with_plan("version one")
    assert s1 == "completed"
    s2, reason = run_with_plan("version two — different content")
    assert s2 == "blocked_by_permissions", s2
    assert reason and "Conflict" in reason


def test_failure_injection_retries_then_succeeds(client):
    from app import tools
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"],
           os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    tools.set_failure("search_knowledge", 2)  # fail twice, then succeed
    try:
        body = _task_body(client, ws["id"], u["access_token"],
                          "Find out why customer retention dropped this month")
    finally:
        tools.clear_failures()
    assert body["status"] == "completed", body
    assert any(s["attempts"] > 1 for s in body["steps"])


def test_permanent_failure_goes_to_dead_letter(client):
    from app import tools
    from app.database import SessionLocal
    from app.models import Job
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"],
           os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    tools.set_failure("search_knowledge", 99)  # never succeeds
    try:
        body = _task_body(client, ws["id"], u["access_token"],
                          "Find out why customer retention dropped this month")
    finally:
        tools.clear_failures()
    assert body["status"] == "failed", body
    assert body["result"] is None  # no fake success
    db = SessionLocal()
    try:
        dlq = db.query(Job).filter(Job.tenant_id == ws["id"],
                                   Job.status == "dead_letter",
                                   Job.ref_id == body["id"]).all()
        assert len(dlq) >= 1
        assert dlq[0].error
    finally:
        db.close()


def test_needs_info_when_no_evidence(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])  # empty workspace, no docs
    body = _task_body(client, ws["id"], u["access_token"],
                      "Why did customer retention drop this month?")
    assert body["status"] == "needs_info", body
    assert body["needs_info_question"]


def test_metrics_include_phase3_reliability(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"],
           os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    _task_body(client, ws["id"], u["access_token"],
               "Find out why customer retention dropped this month")
    r = client.get(f"/api/v1/workspaces/{ws['id']}/admin/metrics",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    m = r.json()
    assert m["avg_step_latency_ms"] is not None
    assert m["retry_rate"] is not None
    assert "jobs_dead_letter" in m and "executions_verified" in m


def test_langgraph_state_machine_is_used(client):
    from app import orchestrator
    assert orchestrator.LANGGRAPH_AVAILABLE is True
    g = orchestrator.build_graph()
    assert g is not None
