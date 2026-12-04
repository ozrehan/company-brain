"""Memory must survive a restart: recreate the app/session (new engine,
new TestClient) and verify conversations, decisions, facts and entities
are still there. SQLite file DB is the persistence layer in dev/test."""
import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def test_memory_survives_restart(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    r = client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": "Who is the Head of Engineering?"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    conv_id = r.json()["conversation_id"]
    r = client.post(f"/api/v1/workspaces/{ws['id']}/tasks",
                    json={"objective": "Summarise the handbook"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201

    # ---- simulate a restart: drop the engine, rebuild a fresh session ----
    from app.database import SessionLocal, engine
    engine.dispose()
    db = SessionLocal()
    try:
        from app.models import Conversation, Decision, Entity, MemoryFact, Message
        assert db.query(Conversation).filter(Conversation.id == conv_id).count() == 1
        assert db.query(Message).filter(Message.conversation_id == conv_id).count() == 2
        assert db.query(Decision).filter(Decision.tenant_id == ws["id"]).count() >= 1
        assert db.query(MemoryFact).filter(MemoryFact.tenant_id == ws["id"]).count() >= 2
        ents = db.query(Entity).filter(Entity.tenant_id == ws["id"]).all()
        assert any(e.name == "Priya Sharma" for e in ents), [e.name for e in ents]
    finally:
        db.close()

    # ---- and the API still serves the same memory after the restart ----
    r = client.get(f"/api/v1/workspaces/{ws['id']}/memory/search?q=Priya",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert r.json()
    r = client.get(f"/api/v1/workspaces/{ws['id']}/memory/entities",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert any(e["name"] == "Priya Sharma" for e in r.json()["entities"])
    assert any(rel["subject"] == "Priya Sharma" and rel["relation"] == "leads"
               for rel in r.json()["relationships"])
    r = client.get(f"/api/v1/workspaces/{ws['id']}/brain/conversations/{conv_id}",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert len(r.json()["messages"]) == 2


def test_memory_search_is_tenant_scoped(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    other = make_user(client, "other@example.com")
    ws2 = make_workspace(client, other["access_token"], "Other")
    r = client.get(f"/api/v1/workspaces/{ws2['id']}/memory/search?q=Priya",
                   headers=auth_headers(other["access_token"]))
    assert r.status_code == 200
    assert r.json() == []
