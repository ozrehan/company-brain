"""First-run contract the frontend depends on (fixed 2026-12-05 after the
live signup/workspace dropdown broke for a real user).

A brand-new account has NO workspace until one is created; creating one
makes it appear in the list immediately; signing in again still lists it.
If any of these break, the frontend topbar shows an empty disabled
"Select workspace" dropdown and every page is dead — so this flow is
tested end to end at the API level.
"""
import uuid


def _register(client, email):
    r = client.post("/api/v1/auth/register", json={
        "email": email, "full_name": "First Run", "password": "testpass123"})
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


def test_signup_then_workspace_appears_and_survives_login(client):
    email = f"firstrun-{uuid.uuid4().hex[:8]}@example.com"
    token = _register(client, email)
    h = {"Authorization": f"Bearer {token}"}

    # 1. New account: no spaces yet (frontend must show "create one",
    #    never a dead dropdown pretending there is something to pick).
    r = client.get("/api/v1/workspaces", headers=h)
    assert r.status_code == 200
    assert r.json() == []

    # 2. Create a space: it is returned and immediately listable.
    r = client.post("/api/v1/workspaces", headers=h,
                    json={"name": "First Run Corp"})
    assert r.status_code == 201, r.text
    ws_id = r.json()["id"]
    assert r.json()["role"] == "owner"

    r = client.get("/api/v1/workspaces", headers=h)
    assert [w["id"] for w in r.json()] == [ws_id]

    # 3. Sign in again (returning user): the same space is still listed,
    #    so the frontend can auto-select it instead of asking for a new one.
    r = client.post("/api/v1/auth/login",
                    json={"email": email, "password": "testpass123"})
    assert r.status_code == 200
    token2 = r.json()["access_token"]
    r = client.get("/api/v1/workspaces",
                   headers={"Authorization": f"Bearer {token2}"})
    assert r.status_code == 200
    assert [w["id"] for w in r.json()] == [ws_id]
    assert r.json()[0]["name"] == "First Run Corp"


def test_workspace_list_requires_auth(client):
    assert client.get("/api/v1/workspaces").status_code == 401
