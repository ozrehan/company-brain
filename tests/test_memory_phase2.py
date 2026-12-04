import os
import tempfile

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload

CONTRADICTORY = """Acme Corp — Q4 Update [SAMPLE DOCUMENT FOR TESTING]

Customer retention rate fell to 98.5% in Q4. Monthly churn rose to 1.0% in Q4.
The Pro tier price is now $129 per month.
"""


def _seed(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    return u, ws


def _upload_text(client, token, ws_id, filename, text):
    path = os.path.join(tempfile.gettempdir(), filename)
    with open(path, "w") as f:
        f.write(text)
    return upload(client, token, ws_id, path)


def test_conflicting_documents_are_both_surfaced(client):
    u, ws = _seed(client)
    _upload_text(client, u["access_token"], ws["id"], "acme_q4_update.txt", CONTRADICTORY)
    r = client.get(f"/api/v1/workspaces/{ws['id']}/memory/conflicts",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    conflicts = r.json()
    assert conflicts, "contradictory retention/churn/price must be flagged"
    topics = {c["topic"] for c in conflicts}
    assert "retention rate" in topics or "churn" in topics or "price" in topics
    # Both sources are named; nothing was silently overwritten.
    assert any("acme_q3_retention_memo.txt" in (c["source_a"] + c["source_b"])
               for c in conflicts)
    assert any("acme_q4_update.txt" in (c["source_a"] + c["source_b"])
               for c in conflicts)
    # The conflicting fact itself is flagged in memory.
    r = client.get(f"/api/v1/workspaces/{ws['id']}/memory/search?q=retention",
                   headers=auth_headers(u["access_token"]))
    assert any(f["kind"] == "conflict" for f in r.json())


def test_temporal_supersede_keeps_old_fact():
    from app.database import SessionLocal
    from app.memory import record_fact, supersede_fact
    db = SessionLocal()
    try:
        old = record_fact(db, "ws-x", kind="fact", content="Retention is 97.9%",
                          confidence=0.9)
        new = record_fact(db, "ws-x", kind="fact", content="Retention is 96.6%",
                          confidence=0.9)
        supersede_fact(db, old, new.id)
        assert old.superseded_by == new.id
        assert old.valid_to is not None
        # Old fact still exists in the DB — history is not rewritten.
        from app.models import MemoryFact
        assert db.query(MemoryFact).filter(MemoryFact.id == old.id).first() is not None
    finally:
        db.close()


def test_conversation_summarised_into_durable_fact(client):
    from app.database import SessionLocal
    from app.memory import summarise_conversation
    from app.models import Conversation, MemoryFact, Message
    u, ws = _seed(client)
    db = SessionLocal()
    try:
        conv = Conversation(tenant_id=ws["id"], user_id=u["user_id"], title="retention chat")
        db.add(conv)
        db.commit()
        for i in range(3):
            db.add(Message(tenant_id=ws["id"], conversation_id=conv.id,
                           role="user", content=f"Question {i} about retention?"))
            db.add(Message(tenant_id=ws["id"], conversation_id=conv.id,
                           role="assistant", content=f"Answer {i}: retention fell."))
        db.commit()
        fact = summarise_conversation(db, ws["id"], conv.id)
        assert fact is not None
        assert fact.kind == "conversation"
        assert "messages:" in fact.content
        assert db.query(MemoryFact).filter(MemoryFact.id == fact.id).first() is not None
    finally:
        db.close()


def test_decision_outcome_is_recorded(client):
    u, ws = _seed(client)
    h = auth_headers(u["access_token"])
    r = client.post(f"/api/v1/workspaces/{ws['id']}/tasks",
                    json={"objective": "Find out why customer retention dropped"},
                    headers=h)
    assert r.status_code == 201, r.text
    decs = client.get(f"/api/v1/workspaces/{ws['id']}/decisions", headers=h).json()
    assert decs
    dec_id = decs[0]["id"]
    r = client.post(f"/api/v1/workspaces/{ws['id']}/decisions/{dec_id}/outcome",
                    json={"outcome": "Hired two support agents; churn fell to 2.4%"},
                    headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["outcome"] == "Hired two support agents; churn fell to 2.4%"
    # Outcome is also a durable memory fact.
    facts = client.get(f"/api/v1/workspaces/{ws['id']}/memory/search?q=Hired",
                       headers=h).json()
    assert any("Hired two support agents" in f["content"] for f in facts)


def test_orchestrator_consults_past_workflows(client):
    u, ws = _seed(client)
    h = auth_headers(u["access_token"])
    client.post(f"/api/v1/workspaces/{ws['id']}/tasks",
                json={"objective": "Find out why customer retention dropped"},
                headers=h)
    client.post(f"/api/v1/workspaces/{ws['id']}/tasks",
                json={"objective": "Find out why customer retention dropped again this month"},
                headers=h)
    decs = client.get(f"/api/v1/workspaces/{ws['id']}/decisions", headers=h).json()
    # The second plan's decision evidence must record the similar past workflow.
    assert any(any("similar_past_workflow" in e for e in d["evidence"])
               for d in decs), decs


def test_memory_search_combines_vector_and_graph(client):
    u, ws = _seed(client)
    r = client.get(f"/api/v1/workspaces/{ws['id']}/memory/search?q=Marcus%20Lee%20retention",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert r.json(), "memory search must return facts for a graph-entity query"
