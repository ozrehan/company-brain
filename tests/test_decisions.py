import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def test_task_logs_decision_and_low_risk_auto_approved(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    r = client.post(f"/api/v1/workspaces/{ws['id']}/tasks",
                    json={"objective": "Find out why retention dropped"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201
    task_id = r.json()["id"]
    r = client.get(f"/api/v1/workspaces/{ws['id']}/decisions",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    decs = [d for d in r.json() if d["task_id"] == task_id]
    assert decs, "task must log a decision"
    d = decs[0]
    assert d["options"] and d["evidence"] and d["decision"]
    assert d["decided_by"] == "agent:orchestrator"
    assert d["risk"] == "low"
    assert d["status"] == "auto_approved"  # default policy allows low-risk


def test_high_risk_decision_stays_pending(client):
    from app.database import SessionLocal
    from app import decisions as dec
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    db = SessionLocal()
    try:
        me = client.get("/api/v1/auth/me", headers=auth_headers(u["access_token"])).json()
        d = dec.log_decision(db, ws["id"], title="Send refund emails to 200 customers",
                             options=[{"action": "send"}, {"action": "hold"}],
                             evidence=[{"document_name": "memo", "text": "churn 3.4%"}],
                             decision="Send emails", decided_by="agent:sales",
                             confidence=0.6, risk="high")
        d_id, d_status = d.id, d.status
    finally:
        db.close()
    assert d_status == "pending"
    r = client.get(f"/api/v1/workspaces/{ws['id']}/decisions",
                   headers=auth_headers(u["access_token"]))
    assert any(x["id"] == d_id and x["status"] == "pending" for x in r.json())
    # Human approves it.
    r = client.post(f"/api/v1/workspaces/{ws['id']}/decisions/{d_id}",
                    json={"decision": "approve"}, headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    assert r.json()["decided_by"].startswith("human:")


def test_policy_controls_auto_approval(client):
    from app.database import SessionLocal
    from app import decisions as dec
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    # Turn off low-risk auto-approval.
    r = client.put(f"/api/v1/workspaces/{ws['id']}/admin/policy",
                   json={"auto_approve_low_risk": False, "auto_approve_medium_risk": False,
                         "allow_draft_email": True, "allow_external_send": False,
                         "max_agent_steps": 10},
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert r.json()["auto_approve_low_risk"] is False
    db = SessionLocal()
    try:
        d = dec.log_decision(db, ws["id"], title="Summarise handbook",
                             options=[{"a": 1}], evidence=[], decision="Summarise",
                             decided_by="agent:research", confidence=0.8, risk="low")
        d_status = d.status
    finally:
        db.close()
    assert d_status == "pending"
    # Policy is visible to members.
    r = client.get(f"/api/v1/workspaces/{ws['id']}/admin/policy",
                   headers=auth_headers(u["access_token"]))
    assert r.json()["auto_approve_low_risk"] is False
