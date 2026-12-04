"""CRITICAL: a user in tenant A must not read tenant B data (403/404)."""
import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def _setup(client):
    a = make_user(client, "a@example.com")
    b = make_user(client, "b@example.com")
    wa = make_workspace(client, a["access_token"], "Tenant A")
    wb = make_workspace(client, b["access_token"], "Tenant B")
    doc = upload(client, a["access_token"], wa["id"],
                 os.path.join(SAMPLES, "acme_handbook.txt"))
    return a, b, wa, wb, doc


def test_cross_tenant_document_denied(client):
    a, b, wa, wb, doc = _setup(client)
    r = client.get(f"/api/v1/workspaces/{wa['id']}/documents/{doc['id']}",
                   headers=auth_headers(b["access_token"]))
    assert r.status_code in (403, 404)


def test_cross_tenant_document_list_is_empty(client):
    a, b, wa, wb, doc = _setup(client)
    r = client.get(f"/api/v1/workspaces/{wb['id']}/documents",
                   headers=auth_headers(b["access_token"]))
    assert r.status_code == 200
    assert r.json() == []


def test_cross_tenant_ask_denied(client):
    a, b, wa, wb, doc = _setup(client)
    r = client.post(f"/api/v1/workspaces/{wa['id']}/brain/ask",
                    json={"question": "What is the leave policy?"},
                    headers=auth_headers(b["access_token"]))
    assert r.status_code in (403, 404)


def test_cross_tenant_task_denied(client):
    a, b, wa, wb, doc = _setup(client)
    t = client.post(f"/api/v1/workspaces/{wa['id']}/tasks",
                    json={"objective": "Summarise the handbook"},
                    headers=auth_headers(a["access_token"])).json()
    r = client.get(f"/api/v1/workspaces/{wa['id']}/tasks/{t['id']}",
                   headers=auth_headers(b["access_token"]))
    assert r.status_code in (403, 404)
    r = client.get(f"/api/v1/workspaces/{wb['id']}/tasks",
                   headers=auth_headers(b["access_token"]))
    assert r.json() == []


def test_cross_tenant_admin_denied(client):
    a, b, wa, wb, doc = _setup(client)
    r = client.get(f"/api/v1/workspaces/{wa['id']}/admin/audit",
                   headers=auth_headers(b["access_token"]))
    assert r.status_code in (403, 404)
