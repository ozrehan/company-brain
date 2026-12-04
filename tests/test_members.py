"""Phase 7: workspace member listing (GET /workspaces/{id}/members)."""
from conftest import auth_headers, make_user, make_workspace


def test_list_members_returns_owner_and_invited(client):
    alice = make_user(client, "alice@example.com")
    bob = make_user(client, "bob@example.com", password="secret456")
    ws = make_workspace(client, alice["access_token"])
    r = client.post(f"/api/v1/workspaces/{ws['id']}/members",
                    json={"email": "bob@example.com", "role": "member"},
                    headers=auth_headers(alice["access_token"]))
    assert r.status_code == 201, r.text
    r = client.get(f"/api/v1/workspaces/{ws['id']}/members",
                   headers=auth_headers(alice["access_token"]))
    assert r.status_code == 200, r.text
    members = r.json()
    assert len(members) == 2
    by_email = {m["email"]: m for m in members}
    assert by_email["alice@example.com"]["role"] == "owner"
    assert by_email["bob@example.com"]["role"] == "member"
    assert all(m["full_name"] for m in members)
    assert all("user_id" in m and "joined_at" in m for m in members)


def test_list_members_hidden_from_non_member(client):
    alice = make_user(client, "alice@example.com")
    carol = make_user(client, "carol@example.com", password="secret456")
    ws = make_workspace(client, alice["access_token"])
    r = client.get(f"/api/v1/workspaces/{ws['id']}/members",
                   headers=auth_headers(carol["access_token"]))
    assert r.status_code == 404


def test_list_members_requires_auth(client):
    alice = make_user(client, "alice@example.com")
    ws = make_workspace(client, alice["access_token"])
    r = client.get(f"/api/v1/workspaces/{ws['id']}/members")
    assert r.status_code == 401
