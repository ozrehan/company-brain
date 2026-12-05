import pytest

from app.providers import Completion


def test_router_eval_records_runs_and_accuracy(client):
    from conftest import auth_headers, make_user, make_workspace
    from app.database import SessionLocal
    from app.models import EvalRun
    from app.router import run_router_eval
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    db = SessionLocal()
    try:
        results = run_router_eval(db, ws["id"])
    finally:
        db.close()
    assert len(results) == 5  # classification, extraction, analysis, code, sensitive
    assert all(r["accuracy"] == 1.0 for r in results), results
    assert all(r["status"] == "done" for r in results)
    db = SessionLocal()
    try:
        assert db.query(EvalRun).filter(EvalRun.tenant_id == ws["id"]).count() == 5
    finally:
        db.close()
    # API surfaces the runs.
    r = client.get(f"/api/v1/workspaces/{ws['id']}/models/eval/runs",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200 and len(r.json()) == 5


def test_router_eval_endpoint_requires_admin(client):
    from conftest import auth_headers, make_user, make_workspace
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.post(f"/api/v1/workspaces/{ws['id']}/models/eval/run",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text  # workspace creator is owner/admin
    assert len(r.json()["results"]) == 5


def test_fallback_chain_uses_next_provider_when_first_fails(monkeypatch):
    """A provider that raises must not crash the request: the next provider
    in the chain is used and the error is recorded."""
    import app.router as router_mod

    class FailingProvider:
        name = "bedrock"
        model = "fake-ergo"
        def is_configured(self):
            return True
        def complete(self, prompt, chunks):
            raise RuntimeError("Bedrock unavailable in test")

    class LocalStub:
        name = "local"
        model = "local-extractive-tfidf"
        def is_configured(self):
            return True
        def complete(self, prompt, chunks):
            return Completion(text="local answer", provider="local",
                              model="local-extractive-tfidf")

    def fake_get_provider(name):
        return FailingProvider() if name == "bedrock" else LocalStub()

    monkeypatch.setattr(router_mod, "get_provider", fake_get_provider)
    r = router_mod.route(task_type="code", complexity=3, sensitivity="internal")
    assert r.provider == "bedrock"  # router still prefers Ergo/Bedrock first
    completion, tried, errors = router_mod.complete_with_fallback(
        r, "write code", [{"document_name": "d", "text": "x"}])
    assert completion.provider == "local"
    assert "bedrock" in errors
    assert tried[0] == "bedrock" and len(tried) == 2


def test_ergo_preferred_for_code_when_bedrock_configured(monkeypatch):
    import app.router as router_mod
    from app.providers import BedrockProvider

    monkeypatch.setattr(BedrockProvider, "is_configured", lambda self: True)
    r = router_mod.route(task_type="code", complexity=4, sensitivity="internal")
    assert r.provider == "bedrock"
    assert r.preferred_family == "ergo"
    assert "Ergo" in r.reason


def test_catalog_has_embedding_info_and_context_limits(client):
    from conftest import auth_headers, make_user, make_workspace
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.get(f"/api/v1/workspaces/{ws['id']}/models/catalog",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    by_family = {x["family"]: x for x in r.json()}
    assert by_family["Amazon Ergo"]["context_tokens"] == 1000000
    assert by_family["Amazon Ergo"]["status"] == "requires_credentials"
    emb = by_family["Embeddings (retrieval)"]
    assert emb["dim"] in (384, 1024)
    assert emb["backend"] in ("sentence-transformers", "fastembed", "hashed-tfidf")
