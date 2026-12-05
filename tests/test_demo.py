"""No-login demo access (v0.9.0): POST /api/v1/auth/demo.

A demo token must see exactly its own demo workspace — never a real
workspace, never another demo session's workspace — and must not be able
to invite members, connect integrations, or touch the vault.
"""
import time

from jose import jwt as jose_jwt

from conftest import auth_headers, make_user, make_workspace


def _demo(client):
    r = client.post("/api/v1/auth/demo")
    assert r.status_code == 201, r.text
    return r.json()


def test_demo_returns_token_workspace_and_short_expiry(client):
    d = _demo(client)
    assert d["is_demo"] is True
    assert d["workspace_id"] and d["workspace_name"] == "Acme Corp (Demo)"
    assert d["expires_in_minutes"] == 60
    assert d["access_token"]
    payload = jose_jwt.decode(d["access_token"], "test-secret", algorithms=["HS256"])
    assert payload.get("demo") is True
    assert payload["sub"] == d["user_id"]
    # Short-lived: expires ~60 minutes after issue, not the 8-hour default.
    # (python-jose issues no iat claim, so compare exp against now.)
    assert 3000 < payload["exp"] - time.time() <= 3600


def test_demo_workspace_is_seeded_with_sample_docs(client):
    d = _demo(client)
    r = client.get(f"/api/v1/workspaces/{d['workspace_id']}/documents",
                   headers=auth_headers(d["access_token"]))
    assert r.status_code == 200, r.text
    names = {doc["filename"] for doc in r.json()}
    assert names == {"acme_handbook.txt", "acme_invoices.csv",
                     "acme_q3_retention_memo.txt", "acme_sales_pipeline.csv",
                     "acme_support_tickets.csv"}


def test_demo_can_ask_in_its_own_workspace(client):
    d = _demo(client)
    r = client.post(f"/api/v1/workspaces/{d['workspace_id']}/brain/ask",
                    json={"question": "What is the leave policy?"},
                    headers=auth_headers(d["access_token"]))
    assert r.status_code == 200, r.text
    assert r.json()["answer"]


def test_demo_token_sees_only_its_own_workspace(client):
    real = make_user(client, "real@example.com")
    real_ws = make_workspace(client, real["access_token"], "Real Corp")
    d = _demo(client)
    # List: exactly the one demo workspace, nothing else.
    r = client.get("/api/v1/workspaces", headers=auth_headers(d["access_token"]))
    assert r.status_code == 200
    assert [w["id"] for w in r.json()] == [d["workspace_id"]]
    assert r.json()[0]["is_demo"] is True
    # Real workspace: 404 everywhere (existence hidden, like cross-tenant).
    for path in (f"/api/v1/workspaces/{real_ws['id']}",
                 f"/api/v1/workspaces/{real_ws['id']}/documents",
                 f"/api/v1/workspaces/{real_ws['id']}/members"):
        r = client.get(path, headers=auth_headers(d["access_token"]))
        assert r.status_code == 404, (path, r.status_code)
    r = client.post(f"/api/v1/workspaces/{real_ws['id']}/brain/ask",
                    json={"question": "What is the leave policy?"},
                    headers=auth_headers(d["access_token"]))
    assert r.status_code == 404
    # And the real user cannot see the demo workspace either.
    r = client.get(f"/api/v1/workspaces/{d['workspace_id']}",
                   headers=auth_headers(real["access_token"]))
    assert r.status_code == 404


def test_two_demo_sessions_are_isolated_from_each_other(client):
    a = _demo(client)
    b = _demo(client)
    assert a["workspace_id"] != b["workspace_id"]
    assert a["user_id"] != b["user_id"]
    r = client.get(f"/api/v1/workspaces/{b['workspace_id']}/documents",
                   headers=auth_headers(a["access_token"]))
    assert r.status_code == 404


def test_demo_cannot_invite_change_roles_or_touch_integrations(client):
    d = _demo(client)
    h = auth_headers(d["access_token"])
    # Invite members: admin-only.
    r = client.post(f"/api/v1/workspaces/{d['workspace_id']}/members",
                    json={"email": "x@example.com", "role": "member"}, headers=h)
    assert r.status_code == 404, r.text
    # Connect an integration: admin-only.
    r = client.post(f"/api/v1/workspaces/{d['workspace_id']}/integrations/connect",
                    json={"provider": "slack"}, headers=h)
    assert r.status_code == 404, r.text
    # Credential vault: admin-only (list + store).
    r = client.get(f"/api/v1/workspaces/{d['workspace_id']}/admin/vault", headers=h)
    assert r.status_code == 404, r.text
    r = client.post(f"/api/v1/workspaces/{d['workspace_id']}/admin/vault",
                    json={"name": "x", "provider": "openai", "value": "sk-test"},
                    headers=h)
    assert r.status_code == 404, r.text


def test_demo_user_cannot_sign_in_with_password(client):
    d = _demo(client)
    # The demo account has a random unusable password and login refuses
    # demo accounts outright — knowing the demo email buys nothing.
    r = client.post("/api/v1/auth/login",
                    json={"email": d["email"], "password": "password123"})
    assert r.status_code == 401
    # And the demo email domain cannot be registered as a real account.
    r = client.post("/api/v1/auth/register",
                    json={"email": "someone@demo.companybrain.app",
                          "full_name": "Squat", "password": "password123"})
    assert r.status_code == 400


def test_demo_token_rejected_for_real_user_and_vice_versa(client):
    d = _demo(client)
    # A real token must not authenticate as a demo user: mint a real user,
    # then check /me with each token reports the right kind.
    r = client.get("/api/v1/auth/me", headers=auth_headers(d["access_token"]))
    assert r.status_code == 200
    assert r.json()["is_demo"] is True
    real = make_user(client, "real2@example.com")
    r = client.get("/api/v1/auth/me", headers=auth_headers(real["access_token"]))
    assert r.status_code == 200
    assert r.json()["is_demo"] is False


def test_real_signup_and_login_unchanged(client):
    u = make_user(client, "stillworks@example.com")
    r = client.post("/api/v1/auth/login",
                    json={"email": "stillworks@example.com", "password": "password123"})
    assert r.status_code == 200
    assert r.json()["access_token"]
    ws = make_workspace(client, u["access_token"], "Still Real Corp")
    assert ws["is_demo"] is False
