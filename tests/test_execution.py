import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def _approval_via_tool(client, ws_id, token, tool, args):
    from app.database import SessionLocal
    from app import tools
    db = SessionLocal()
    try:
        me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()
        res = tools.execute_tool(db, ws_id, me["id"], tool, args)
    finally:
        db.close()
    assert res["status"] == "approval_required", res
    return res["approval_id"]


def _approve(client, ws_id, token, ap_id, decision="approve"):
    return client.post(f"/api/v1/workspaces/{ws_id}/admin/approvals/{ap_id}",
                       json={"decision": decision}, headers=auth_headers(token))


def test_approve_send_email_executes_to_outbox(client):
    from app.models import ExecutionRecord
    from app.database import SessionLocal
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    ap_id = _approval_via_tool(client, ws["id"], u["access_token"], "send_email",
                               {"to": "team@acme.example", "subject": "Retention update",
                                "body": "Retention fell to 96.6% in Q3."})
    r = _approve(client, ws["id"], u["access_token"], ap_id)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "approved"
    ex = body["execution"]
    assert ex["status"] == "executed" and ex["verified"] is True
    # Outbox-only by default (no SMTP configured) — honestly labelled.
    assert ex["delivery"] == "outbox"
    assert ex["artefact_path"] and ex["artefact_path"].endswith(".eml")
    path = os.path.join("outbox", ex["artefact_path"])
    assert os.path.exists(path) and os.path.getsize(path) > 0
    with open(path, "rb") as f:
        assert b"Retention update" in f.read()
    # Artefact download endpoint serves the same file, tenant-scoped.
    fn = os.path.basename(ex["artefact_path"])
    r = client.get(f"/api/v1/workspaces/{ws['id']}/admin/artefacts/outbox/{fn}",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200 and b"Retention update" in r.content


def test_reject_executes_nothing(client):
    from app.database import SessionLocal
    from app.models import ExecutionRecord
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    ap_id = _approval_via_tool(client, ws["id"], u["access_token"], "send_email",
                               {"to": "a@b.com", "subject": "s", "body": "b"})
    r = _approve(client, ws["id"], u["access_token"], ap_id, decision="reject")
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert r.json()["execution"] is None
    db = SessionLocal()
    try:
        assert db.query(ExecutionRecord).filter(
            ExecutionRecord.approval_id == ap_id).count() == 0
    finally:
        db.close()


def test_approve_twice_executes_once(client):
    from app.database import SessionLocal
    from app.models import ExecutionRecord
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    ap_id = _approval_via_tool(client, ws["id"], u["access_token"], "send_email",
                               {"to": "a@b.com", "subject": "once", "body": "b"})
    r1 = _approve(client, ws["id"], u["access_token"], ap_id)
    assert r1.status_code == 200
    r2 = _approve(client, ws["id"], u["access_token"], ap_id)
    assert r2.status_code == 400  # already decided — cannot execute again
    db = SessionLocal()
    try:
        assert db.query(ExecutionRecord).filter(
            ExecutionRecord.approval_id == ap_id).count() == 1
    finally:
        db.close()


def test_transfer_money_never_executes(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    ap_id = _approval_via_tool(client, ws["id"], u["access_token"], "transfer_money",
                               {"amount": 1000, "destination": "acct-1"})
    r = _approve(client, ws["id"], u["access_token"], ap_id)
    assert r.status_code == 200
    assert r.json()["execution"]["status"] == "blocked"
    assert r.json()["execution"]["verified"] is False


def test_delete_needs_second_confirmation_then_soft_deletes(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    doc = upload(client, u["access_token"], ws["id"],
                 os.path.join(SAMPLES, "acme_handbook.txt"))
    # Without confirm=True the approved delete is blocked.
    ap_id = _approval_via_tool(client, ws["id"], u["access_token"], "delete_document",
                               {"document_id": doc["id"]})
    r = _approve(client, ws["id"], u["access_token"], ap_id)
    assert r.json()["execution"]["status"] == "blocked"
    docs = client.get(f"/api/v1/workspaces/{ws['id']}/documents",
                      headers=auth_headers(u["access_token"])).json()
    assert any(d["id"] == doc["id"] and d["status"] != "deleted" for d in docs)
    # With confirm=True it soft-deletes (row kept, restorable).
    ap_id = _approval_via_tool(client, ws["id"], u["access_token"], "delete_document",
                               {"document_id": doc["id"], "confirm": True})
    r = _approve(client, ws["id"], u["access_token"], ap_id)
    assert r.json()["execution"]["status"] == "executed"
    assert r.json()["execution"]["verified"] is True
    docs = client.get(f"/api/v1/workspaces/{ws['id']}/documents",
                      headers=auth_headers(u["access_token"])).json()
    assert any(d["id"] == doc["id"] and d["status"] == "deleted" for d in docs)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/documents/{doc['id']}/restore",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200 and r.json()["status"] == "indexed"


def test_export_data_approved_executes_real_file(client):
    from app.database import SessionLocal
    from app.models import Approval
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"],
           os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    db = SessionLocal()
    try:
        me = client.get("/api/v1/auth/me", headers=auth_headers(u["access_token"])).json()
        ap = Approval(tenant_id=ws["id"], action="export_data",
                      payload={"format": "csv"}, requested_by=me["id"])
        db.add(ap)
        db.commit()
        ap_id = ap.id
    finally:
        db.close()
    r = _approve(client, ws["id"], u["access_token"], ap_id)
    assert r.status_code == 200
    ex = r.json()["execution"]
    assert ex["status"] == "executed" and ex["verified"] is True
    assert os.path.exists(os.path.join("exports", ex["artefact_path"]))
