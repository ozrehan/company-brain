"""Phase 6 tests: all 15 agents, cross-department workflows, monitors,
KPIs, governed autonomy, agent challenge, continuous evaluation."""
import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def _setup(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])["id"]
    h = auth_headers(u["access_token"])
    for fn in ("acme_handbook.txt", "acme_q3_retention_memo.txt",
               "acme_invoices.csv", "acme_sales_pipeline.csv",
               "acme_support_tickets.csv"):
        upload(client, u["access_token"], ws, os.path.join(SAMPLES, fn))
    return u, ws, h


def test_all_fifteen_agents_implemented(client):
    _u, ws, h = _setup(client)
    r = client.get(f"/api/v1/workspaces/{ws}/agents", headers=h)
    assert r.status_code == 200
    agents = {a["id"]: a for a in r.json()}
    assert len(agents) == 15, list(agents)
    assert all(a["status"] == "implemented" for a in agents.values())
    assert "agent_analyse" in agents["executive"]["tools"]
    assert "agent_analyse" in agents["security"]["tools"]


def test_new_agent_handlers_via_orchestrator(client):
    _u, ws, h = _setup(client)
    cases = [
        ("Executive summary: prioritise operational problems",
         "executive", "executive_summary"),
        ("Engineering code review of GitHub issues", "engineering", "code_summary"),
        ("Procurement supplier contract review", "procurement", "contract_terms"),
        ("Operations process health check", "operations", "process_health"),
        ("Security audit log and injection review", "security", "audit_events"),
    ]
    for objective, agent, key in cases:
        r = client.post(f"/api/v1/workspaces/{ws}/tasks",
                        json={"objective": objective}, headers=h)
        assert r.status_code == 201, r.text
        assert r.json()["status"] == "completed", r.json()
        assert any(s["agent_id"] == agent for s in r.json()["steps"]), r.json()
        assert key in (r.json()["result"] or ""), r.json()["result"]


def test_retention_workflow_cross_department(client):
    _u, ws, h = _setup(client)
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/workflows/run",
                    json={"template": "retention",
                          "objective": "Find out why retention dropped and fix it"},
                    headers=h)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["parent"]["status"] == "completed", body["parent"]["result"]
    assert len(body["children"]) == 6
    assert all(c["status"] == "completed" for c in body["children"]), body["children"]
    titles = " ".join(c["title"] for c in body["children"])
    for dept in ("data_analysis", "support", "sales", "finance", "marketing", "executive"):
        assert dept in titles, titles
    assert "retention" in body["parent"]["result"].lower()
    assert body["autonomy"]["mode"] in ("auto", "approval_required")
    r = client.get(f"/api/v1/workspaces/{ws}/autonomy/workflows/runs", headers=h)
    assert r.status_code == 200 and len(r.json()) == 1


def test_other_workflow_templates(client):
    _u, ws, h = _setup(client)
    for template, n in (("product_launch", 6), ("quarterly_review", 5)):
        r = client.post(f"/api/v1/workspaces/{ws}/autonomy/workflows/run",
                        json={"template": template}, headers=h)
        assert r.status_code == 201, r.text
        assert len(r.json()["children"]) == n
        assert r.json()["parent"]["status"] == "completed", r.json()["parent"]["result"]
        assert all(c["status"] == "completed" for c in r.json()["children"])
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/workflows/run",
                    json={"template": "nope"}, headers=h)
    assert r.status_code == 400


def test_kpis_computed_from_real_data(client):
    _u, ws, h = _setup(client)
    r = client.get(f"/api/v1/workspaces/{ws}/autonomy/analytics/kpis", headers=h)
    assert r.status_code == 200
    by_name = {k["name"]: k for k in r.json()["kpis"]}
    assert by_name["revenue_total"]["value"] == 16240
    assert by_name["pipeline_value"]["value"] == 56500  # 12000+8000+15000+5000+9500+3000+4000
    assert by_name["retention_rate"]["value"] == 96.6
    assert by_name["retention_rate"]["trend"] == "down"
    assert by_name["churn_rate"]["value"] == 3.4
    assert by_name["ticket_volume"]["value"] == 6
    assert by_name["open_tickets"]["value"] == 5
    assert by_name["high_priority_tickets"]["value"] == 2
    assert by_name["revenue_total"]["trend"] in ("up", "down", "flat", "unknown")


def test_kpis_empty_state_without_data(client):
    u = make_user(client, email="empty@example.com")
    ws = make_workspace(client, u["access_token"], name="Empty Co")["id"]
    h = auth_headers(u["access_token"])
    r = client.get(f"/api/v1/workspaces/{ws}/autonomy/analytics/kpis", headers=h)
    assert r.status_code == 200
    assert r.json()["kpis"] == []
    assert "No usable data" in r.json()["note"]


def test_retention_monitor_triggers_alert_and_task_once(client):
    _u, ws, h = _setup(client)
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/monitors",
                    json={"name": "Churn watch", "kind": "retention", "threshold": 3.0},
                    headers=h)
    assert r.status_code == 201
    mid = r.json()["id"]
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/monitors/{mid}/run", headers=h)
    assert r.status_code == 200
    assert r.json()["triggered"] is True and r.json()["value"] == 3.4
    assert r.json()["alert_id"]
    # Second run: same open alert, no duplicate.
    r2 = client.post(f"/api/v1/workspaces/{ws}/autonomy/monitors/{mid}/run", headers=h)
    assert r2.json()["alert_id"] == r.json()["alert_id"]
    r = client.get(f"/api/v1/workspaces/{ws}/autonomy/alerts", headers=h)
    assert len(r.json()) == 1
    alert = r.json()[0]
    assert "3.4%" in alert["message"] and alert["task_id"]
    r = client.get(f"/api/v1/workspaces/{ws}/tasks/{alert['task_id']}", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "needs_info"
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/alerts/{alert['id']}/acknowledge",
                    headers=h)
    assert r.json()["status"] == "acknowledged"


def test_doc_change_and_cost_monitors(client):
    _u, ws, h = _setup(client)
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/monitors",
                    json={"name": "Docs", "kind": "doc_change"}, headers=h)
    mid = r.json()["id"]
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/monitors/{mid}/run", headers=h)
    assert r.json()["triggered"] is False  # nothing new since creation
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tf:
        tf.write("Acme Corp — Q4 update [SAMPLE]\n\nA new support agent joined in Q4.\n")
        new_path = tf.name
    with open(new_path, "rb") as f:
        rr = client.post(f"/api/v1/workspaces/{ws}/documents",
                         files={"file": ("acme_q4_update.txt", f, "text/plain")}, headers=h)
    assert rr.status_code == 201, rr.text
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/monitors/{mid}/run", headers=h)
    assert r.json()["triggered"] is True
    # Cost monitor: seed a real router decision with spend, budget $1.
    from app.database import SessionLocal
    from app.models import RouterDecision
    _db = SessionLocal()
    try:
        _db.add(RouterDecision(tenant_id=ws, task_type="analysis", provider="bedrock",
                               model="ergo", est_cost=5.0))
        _db.commit()
    finally:
        _db.close()
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/monitors",
                    json={"name": "Spend", "kind": "cost", "threshold": 1.0}, headers=h)
    mid2 = r.json()["id"]
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/monitors/{mid2}/run", headers=h)
    assert r.json()["triggered"] is True and r.json()["value"] == 5.0
    # Integration-health monitor: no error integrations -> no alert.
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/monitors",
                    json={"name": "Health", "kind": "integration_health"}, headers=h)
    r = client.post(
        f"/api/v1/workspaces/{ws}/autonomy/monitors/{r.json()['id']}/run", headers=h)
    assert r.json()["triggered"] is False


def test_policy_change_changes_behaviour(client):
    _u, ws, h = _setup(client)
    # Default: low-risk auto-approved.
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/policy-check",
                    json={"action": "workflow_summary", "risk": "low"}, headers=h)
    assert r.json()["mode"] == "auto" and r.json()["approval_id"] is None
    # Tighten the policy: low-risk now needs approval.
    r = client.put(f"/api/v1/workspaces/{ws}/admin/policy",
                   json={"auto_approve_low_risk": False, "auto_approve_medium_risk": False,
                         "allow_draft_email": True, "allow_external_send": False,
                         "max_agent_steps": 10}, headers=h)
    assert r.status_code == 200
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/policy-check",
                    json={"action": "workflow_summary", "risk": "low"}, headers=h)
    assert r.json()["mode"] == "approval_required"
    assert r.json()["approval_id"]
    # High risk always needs approval, whatever the policy says.
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/policy-check",
                    json={"action": "transfer_money", "risk": "high"}, headers=h)
    assert r.json()["mode"] == "approval_required"


def test_challenge_flags_unsupported_claims(client):
    _u, ws, h = _setup(client)
    claims = [
        {"text": "Retention fell to 96.6% in Q3.",
         "citations": [{"document_name": "acme_q3_retention_memo.txt", "text": "retention"}]},
        {"text": "Revenue doubled overnight.",
         "citations": []},
        {"text": "The board approved a merger.",
         "citations": [{"document_name": "board_minutes_secret.txt", "text": "merger"}]},
    ]
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/challenge",
                    json={"claims": claims}, headers=h)
    assert r.status_code == 200
    assert len(r.json()["supported"]) == 1
    assert len(r.json()["flagged"]) == 2
    assert "2 claim(s) flagged" in r.json()["verdict"]
    r = client.get(f"/api/v1/workspaces/{ws}/decisions", headers=h)
    assert any("challenge" in (d.get("title") or "").lower() for d in r.json())


def test_eval_loop_records_history_and_recommendation(client):
    _u, ws, h = _setup(client)
    # Seed a weak adapter so the loop has something real to recommend.
    from app.database import SessionLocal
    from app.models import TrainingJob, User
    db = SessionLocal()
    try:
        uid = db.query(User).filter(User.email == "alice@example.com").first().id
        db.add(TrainingJob(tenant_id=ws, dataset_version_id="seed",
                           name="weak adapter", status="completed", f1_score=0.4,
                           created_by=uid))
        db.commit()
    finally:
        db.close()
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/eval/run", headers=h)
    assert r.status_code == 200
    assert r.json()["eval_tasks"] == 5
    assert r.json()["router_mean_accuracy"] == 1.0
    assert any(rec["kind"] == "retraining" for rec in r.json()["recommendations"])
    r = client.get(f"/api/v1/workspaces/{ws}/autonomy/eval/history", headers=h)
    assert r.status_code == 200
    assert len(r.json()["eval_runs"]) == 5
    assert len(r.json()["recommendations"]) >= 1
    rec_id = r.json()["recommendations"][0]["id"]
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/eval/recommendations/{rec_id}",
                    json={"decision": "approve"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert "No production config was changed" in r.json()["note"]


def test_worker_dispatches_monitor_and_eval_jobs(client):
    _u, ws, h = _setup(client)
    from app.database import SessionLocal
    from app.worker import enqueue_job, run_job_once
    r = client.post(f"/api/v1/workspaces/{ws}/autonomy/monitors",
                    json={"name": "Churn", "kind": "retention", "threshold": 3.0}, headers=h)
    mid = r.json()["id"]
    db = SessionLocal()
    try:
        job = enqueue_job(db, ws, "monitor_run", {"monitor_id": mid})
        job = run_job_once(db, job)
        assert job.status == "done", job.error
        job2 = enqueue_job(db, ws, "eval_loop", {})
        job2 = run_job_once(db, job2)
        assert job2.status == "done", job2.error
        job3 = enqueue_job(db, ws, "workflow_run",
                           {"template": "quarterly_review"})
        job3 = run_job_once(db, job3)
        assert job3.status == "done", job3.error
        assert job3.result["children"] == 5
    finally:
        db.close()


def test_autonomy_tenant_isolation(client):
    _u, ws, h = _setup(client)
    u2 = make_user(client, email="outsider@example.com")
    h2 = auth_headers(u2["access_token"])
    r = client.get(f"/api/v1/workspaces/{ws}/autonomy/analytics/kpis", headers=h2)
    assert r.status_code in (403, 404)
    r = client.get(f"/api/v1/workspaces/{ws}/autonomy/alerts", headers=h2)
    assert r.status_code in (403, 404)
