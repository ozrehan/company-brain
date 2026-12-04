from conftest import auth_headers, make_user


def test_register_and_login(client):
    u = make_user(client)
    r = client.post("/api/v1/auth/login",
                    json={"email": "alice@example.com", "password": "password123"})
    assert r.status_code == 200
    assert r.json()["access_token"]
    r = client.get("/api/v1/auth/me", headers=auth_headers(r.json()["access_token"]))
    assert r.status_code == 200
    assert r.json()["email"] == "alice@example.com"


def test_duplicate_register_rejected(client):
    make_user(client)
    r = client.post("/api/v1/auth/register",
                    json={"email": "alice@example.com", "full_name": "Alice", "password": "password123"})
    assert r.status_code == 400


def test_wrong_password_rejected(client):
    make_user(client)
    r = client.post("/api/v1/auth/login",
                    json={"email": "alice@example.com", "password": "wrongpass"})
    assert r.status_code == 401


def test_unauthenticated_workspace_list_rejected(client):
    assert client.get("/api/v1/workspaces").status_code == 401


def test_health_public(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/readiness").json()["status"] == "ready"
