"""Best-of-best providers: Claude + Gemini are optional, paid, closed
providers behind the router. Without keys they must never be used and
the router must fall back to local. Cloud fine-tuning must support
gemini (Google fine-tune API) and fail honestly for anthropic (no
general fine-tune API)."""
import pytest

from app.providers import AnthropicProvider, GeminiProvider, MODEL_CATALOG, NotConfigured
from app.router import best_available_providers, route
from conftest import auth_headers, make_user, make_workspace


def test_catalog_includes_claude_and_gemini_as_requires_credentials(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.get(f"/api/v1/workspaces/{ws['id']}/models/catalog",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    by_family = {x["family"]: x for x in r.json()}
    assert by_family["Anthropic Claude"]["status"] == "requires_credentials"
    assert by_family["Anthropic Claude"]["provider_configured"] is False
    assert by_family["Google Gemini"]["status"] == "requires_credentials"
    assert by_family["Google Gemini"]["provider_configured"] is False
    assert by_family["Amazon Ergo"]["status"] == "requires_credentials"


def test_claude_and_gemini_raise_not_configured_without_keys():
    with pytest.raises(NotConfigured):
        AnthropicProvider().complete("hi", [])
    with pytest.raises(NotConfigured):
        GeminiProvider().complete("hi", [])
    assert AnthropicProvider().is_configured() is False
    assert GeminiProvider().is_configured() is False


def test_router_prefers_local_when_no_paid_provider_configured():
    r = route(task_type="analysis", complexity=5, sensitivity="internal")
    assert r.provider == "local", r
    # Fallback chain only ever lists *configured* providers; with no keys
    # that is just local. The paid providers are still registered in the
    # catalog (tested above) and join the chain the moment a key is set.
    assert set(r.fallback) <= {"local"}
    r = route(task_type="code", complexity=3, sensitivity="internal")
    assert r.provider == "local", r
    assert best_available_providers() == ["local"]


def test_router_uses_configured_best_provider(monkeypatch):
    import app.providers as prov

    monkeypatch.setattr(prov.AnthropicProvider, "is_configured", lambda self: True)
    r = route(task_type="analysis", complexity=5, sensitivity="internal")
    assert r.provider == "anthropic", r
    assert r.preferred_family == "claude"


def test_model_config_accepts_anthropic_and_gemini(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    for provider in ("anthropic", "gemini"):
        r = client.post(f"/api/v1/workspaces/{ws['id']}/models/configs",
                        json={"provider": provider, "model_name": "test"},
                        headers=auth_headers(u["access_token"]))
        assert r.status_code == 201, r.text


def test_gemini_cloud_finetune_fails_honestly_without_key(client):
    from test_training import LABELS
    from conftest import SAMPLES, upload
    import os

    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    doc_ids = [upload(client, u["access_token"], ws["id"],
                      os.path.join(SAMPLES, fn))["id"]
               for fn in ("acme_handbook.txt", "acme_q3_retention_memo.txt")]
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/datasets",
                    json={"name": "D", "source_document_ids": doc_ids,
                          "consent_given": True, "examples": LABELS},
                    headers=auth_headers(u["access_token"]))
    ds = r.json()
    ver_id = ds["versions"][0]["id"]
    client.post(f"/api/v1/workspaces/{ws['id']}/training/datasets/{ds['id']}/versions/{ver_id}/approve",
                headers=auth_headers(u["access_token"]))
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs?version_id={ver_id}",
                    json={"name": "gemini ft", "job_type": "cloud_finetune",
                          "cloud_provider": "gemini"},
                    headers=auth_headers(u["access_token"]))
    job = r.json()
    assert job["status"] == "failed", job
    assert job["cloud_provider"] == "gemini"
    assert job["cloud_cost_estimate"] is not None
    # Anthropic has no fine-tune API at all.
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs?version_id={ver_id}",
                    json={"name": "claude ft", "job_type": "cloud_finetune",
                          "cloud_provider": "anthropic"},
                    headers=auth_headers(u["access_token"]))
    job = r.json()
    assert job["status"] == "failed", job
    assert "no general fine-tuning" in job["error"].lower() or "fine-tun" in job["error"].lower()


def test_eval_records_best_available_providers(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.post(f"/api/v1/workspaces/{ws['id']}/models/eval/run",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    assert len(r.json()["results"]) == 5
    r = client.get(f"/api/v1/workspaces/{ws['id']}/models/eval/runs",
                   headers=auth_headers(u["access_token"]))
    assert r.json()[0]["detail"]["best_available"] == ["local"]
