import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def _seed(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    return u, ws


def test_profile_crud_and_context(client):
    u, ws = _seed(client)
    h = auth_headers(u["access_token"])
    r = client.put(f"/api/v1/workspaces/{ws['id']}/profile",
                   json={"industry": "Software", "mission": "Make customer relationships simple",
                         "products": ["Acme CRM"], "departments": ["Sales", "Support"],
                         "goals": ["improving customer retention"],
                         "policies": ["security training within 30 days"]},
                   headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["products"] == ["Acme CRM"]
    r = client.get(f"/api/v1/workspaces/{ws['id']}/profile", headers=h)
    assert r.json()["mission"] == "Make customer relationships simple"
    r = client.get(f"/api/v1/workspaces/{ws['id']}/profile/context", headers=h)
    assert r.status_code == 200
    assert "Acme CRM" in r.json()["text"]
    assert "Marcus Lee" in r.json()["text"]  # top graph entities included
    assert r.json()["has_profile"] is True


def test_profile_is_tenant_isolated(client):
    u, ws = _seed(client)
    u2 = make_user(client, "other@example.com")
    ws2 = make_workspace(client, u2["access_token"], "Other Co")
    r = client.get(f"/api/v1/workspaces/{ws['id']}/profile",
                   headers=auth_headers(u2["access_token"]))
    assert r.status_code in (403, 404)


def test_ask_with_profile_context_cites_profile(client):
    u, ws = _seed(client)
    h = auth_headers(u["access_token"])
    client.put(f"/api/v1/workspaces/{ws['id']}/profile",
               json={"industry": "Software",
                     "mission": "Make customer relationships simple",
                     "products": ["Acme CRM"],
                     "goals": ["improving customer retention"]}, headers=h)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": "What is Acme CRM and what is our goal for retention?"},
                    headers=h)
    assert r.status_code == 200, r.text
    names = [c["document_name"] for c in r.json()["citations"]]
    assert "Company Profile" in names, names
    assert "Acme CRM" in r.json()["answer"]
    # Citations carry per-signal scores (regression: they were dropped by the schema).
    cit = r.json()["citations"][0]
    assert {"score", "vector", "tfidf", "fts", "graph_expanded"} <= set(cit)
    assert cit["score"] > 0
