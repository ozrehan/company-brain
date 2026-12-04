import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def _seed(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    return u, ws


def test_ask_cites_correct_source(client):
    u, ws = _seed(client)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": "Why did customer retention drop in Q3?"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["provider"] == "local"
    assert body["citations"], "answer must cite sources"
    assert any(c["document_name"] == "acme_q3_retention_memo.txt" for c in body["citations"])
    assert "3.4" in body["answer"] or "support" in body["answer"].lower()


def test_ask_leave_policy(client):
    u, ws = _seed(client)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": "How many days of paid annual leave do employees get?"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert any(c["document_name"] == "acme_handbook.txt" for c in r.json()["citations"])
    assert "20" in r.json()["answer"]


def test_ask_no_documents(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": "What is our retention rate?"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert r.json()["citations"] == []
    assert "could not find" in r.json()["answer"].lower()
