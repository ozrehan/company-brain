import os

from conftest import auth_headers, make_user, make_workspace


def test_model_catalog_lists_all_families(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.get(f"/api/v1/workspaces/{ws['id']}/models/catalog",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    families = {c["family"] for c in r.json()}
    for expected in ("Amazon Ergo", "Amazon Nova", "Qwen", "DeepSeek", "Mistral",
                     "Google Gemma", "Meta Llama", "OpenAI gpt-oss", "NVIDIA Nemotron",
                     "Local extractive (TF-IDF)"):
        assert expected in families, families
    local = [c for c in r.json() if c["provider"] == "local"][0]
    assert local["status"] == "available" and local["provider_configured"] is True
    ergo = [c for c in r.json() if c["family"] == "Amazon Ergo"][0]
    # Ergo launched 1 Dec 2026 (Phase 2): available via Bedrock with AWS
    # credentials — no longer "not_available", still not runnable without keys.
    assert ergo["status"] == "requires_credentials"
    assert ergo["context_tokens"] == 1000000


def test_integrations_registry_covers_all_named_systems(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.get(f"/api/v1/workspaces/{ws['id']}/integrations",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    providers = {i["provider"] for i in r.json()}
    for expected in ("google_workspace", "microsoft365", "slack", "teams", "github",
                     "gitlab", "jira", "linear", "notion", "salesforce", "hubspot",
                     "servicenow", "postgres", "mysql", "internal_api"):
        assert expected in providers
    assert all(i["status"] in ("disconnected", "not_configured") for i in r.json())


def test_vault_stores_encrypted_and_never_returns_value(client, monkeypatch):
    from cryptography.fernet import Fernet
    from app import vault as vault_mod
    vault_mod.VAULT_KEY = Fernet.generate_key().decode()
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.post(f"/api/v1/workspaces/{ws['id']}/admin/vault",
                    json={"name": "github-token", "provider": "github", "value": "ghp_secret123"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201, r.text
    assert "ghp_secret123" not in r.text
    r = client.get(f"/api/v1/workspaces/{ws['id']}/admin/vault",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert len(r.json()) == 1
    assert "value" not in r.json()[0] and "encrypted_value" not in r.json()[0]
    # The stored value is encrypted at rest and decrypts server-side only.
    from app.database import SessionLocal
    from app.models import Credential
    db = SessionLocal()
    try:
        row = db.query(Credential).filter(Credential.tenant_id == ws["id"]).first()
        assert row.encrypted_value != "ghp_secret123"
        assert vault_mod.decrypt(row.encrypted_value) == "ghp_secret123"
    finally:
        db.close()
    # Revoke.
    r = client.delete(f"/api/v1/workspaces/{ws['id']}/admin/vault/{r.json()[0]['id']}",
                      headers=auth_headers(u["access_token"]))
    assert r.status_code == 200


def test_metrics_endpoint(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.get(f"/api/v1/workspaces/{ws['id']}/admin/metrics",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert "task_success_rate" in r.json() and "router_decisions_recorded" in r.json()
