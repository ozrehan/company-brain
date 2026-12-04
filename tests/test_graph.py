import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def _seed(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    return u, ws


def test_graph_extracts_people_departments_products_money(client):
    u, ws = _seed(client)
    r = client.get(f"/api/v1/workspaces/{ws['id']}/memory/graph",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    names = {e["name"]: e["type"] for e in r.json()["entities"]}
    assert names.get("Marcus Lee") == "person"
    assert names.get("Priya Sharma") == "person"
    assert names.get("Sales") == "department"
    assert names.get("Acme CRM") == "product"
    assert any(n.startswith("$99") for n in names), names
    rels = {(x["subject"], x["relation"], x["object"]) for x in r.json()["relationships"]}
    assert ("Marcus Lee", "leads", "Sales") in rels
    assert ("Priya Sharma", "leads", "Engineering") in rels


def test_entity_neighbours_with_evidence(client):
    u, ws = _seed(client)
    r = client.get(f"/api/v1/workspaces/{ws['id']}/memory/entities/Marcus%20Lee",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["entity"]["name"] == "Marcus Lee"
    assert any(n["name"] == "Sales" for n in body["neighbours"])
    # No duplicate (name, relation) neighbours.
    assert len({(n["name"], n["relation"]) for n in body["neighbours"]}) == len(body["neighbours"])
    assert body["evidence"], "neighbours must carry evidence chunks"
    r = client.get(f"/api/v1/workspaces/{ws['id']}/memory/entities/Nobody%20Here",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 404


def test_graph_is_tenant_isolated(client):
    u, ws = _seed(client)
    u2 = make_user(client, "other@example.com")
    ws2 = make_workspace(client, u2["access_token"], "Other Co")
    r = client.get(f"/api/v1/workspaces/{ws2['id']}/memory/graph",
                   headers=auth_headers(u2["access_token"]))
    assert r.status_code == 200
    assert r.json()["entities"] == []


def test_graph_expansion_in_search(client):
    from app.database import SessionLocal
    from app.retrieval import search_with_graph
    u, ws = _seed(client)
    db = SessionLocal()
    try:
        results = search_with_graph(db, ws["id"], "why did customer retention drop", top_k=3)
        assert results
        assert results[0]["document_name"] == "acme_q3_retention_memo.txt"
        # Graph-expanded chunks (if any) are explicitly marked.
        for r in results:
            assert "graph_expanded" in r
    finally:
        db.close()
