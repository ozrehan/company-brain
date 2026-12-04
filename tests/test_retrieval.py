import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def _seed(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    return u, ws


def test_retrieval_finds_retention_doc(client):
    from app.database import SessionLocal
    from app.retrieval import search
    u, ws = _seed(client)
    db = SessionLocal()
    try:
        results = search(db, ws["id"], "why did customer retention drop", top_k=5)
    finally:
        db.close()
    assert results
    assert results[0]["document_name"] == "acme_q3_retention_memo.txt"
    assert results[0]["score"] > 0


def test_retrieval_empty_tenant(client):
    from app.database import SessionLocal
    from app.retrieval import search
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    db = SessionLocal()
    try:
        assert search(db, ws["id"], "anything", top_k=5) == []
    finally:
        db.close()


def test_retrieval_never_returns_other_tenant_chunks(client):
    from app.database import SessionLocal
    from app.retrieval import search
    u, ws = _seed(client)
    u2 = make_user(client, "other@example.com")
    ws2 = make_workspace(client, u2["access_token"], "Other Co")
    db = SessionLocal()
    try:
        assert search(db, ws2["id"], "retention churn", top_k=5) == []
    finally:
        db.close()
