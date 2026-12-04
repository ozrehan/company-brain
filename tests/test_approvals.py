from conftest import auth_headers, make_user, make_workspace


def test_approval_flow(client):
    from app.database import SessionLocal
    from app import tools
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    # Trigger a high-risk tool to create an approval.
    db = SessionLocal()
    try:
        # resolve real user id via /me
        me = client.get("/api/v1/auth/me", headers=auth_headers(u["access_token"])).json()
        res = tools.execute_tool(db, ws["id"], me["id"], "delete_document",
                                 {"document_id": "doc-1"})
    finally:
        db.close()
    assert res["status"] == "approval_required"
    ap_id = res["approval_id"]
    r = client.get(f"/api/v1/workspaces/{ws['id']}/admin/approvals",
                   headers=auth_headers(u["access_token"]))
    assert len(r.json()) == 1
    r = client.post(f"/api/v1/workspaces/{ws['id']}/admin/approvals/{ap_id}",
                    json={"decision": "approve"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    # Phase 3: delete without the second confirmation is blocked, not executed.
    assert r.json()["execution"]["status"] == "blocked"
    assert "blocked" in r.json()["note"]
    r = client.get(f"/api/v1/workspaces/{ws['id']}/admin/approvals",
                   headers=auth_headers(u["access_token"]))
    assert r.json() == []


def test_viewer_cannot_decide_approvals(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    v = make_user(client, "viewer@example.com")
    # owner invites viewer
    r = client.post(f"/api/v1/workspaces/{ws['id']}/members",
                    json={"email": "viewer@example.com", "role": "viewer"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201
    r = client.get(f"/api/v1/workspaces/{ws['id']}/admin/approvals",
                   headers=auth_headers(v["access_token"]))
    assert r.status_code == 404  # admin-only surface is hidden from viewers
