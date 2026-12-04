"""Phase 4 — Enterprise Integrations tests.

Sync logic is tested for real against httpx.MockTransport stub servers
returning each provider's real JSON shapes (labelled fixtures here, not
product behaviour). Live services are NOT contacted: no credentials exist
on this VM, and the tests assert that sync without credentials fails
honestly (401) instead of faking success.
"""
import base64
import hashlib
import hmac
import json

import httpx
import pytest
from cryptography.fernet import Fernet

from conftest import auth_headers, make_user, make_workspace


@pytest.fixture(autouse=True)
def vault_key():
    from app import vault as vault_mod
    vault_mod.VAULT_KEY = Fernet.generate_key().decode()
    yield
    vault_mod.VAULT_KEY = None


@pytest.fixture(autouse=True)
def clear_transports():
    from app import connectors as conn_mod
    yield
    for p in list(conn_mod._TEST_TRANSPORTS):
        conn_mod.set_test_transport(p, None)


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


# ---------------------------------------------------------------------------
# Stub servers (httpx.MockTransport) — real provider JSON shapes
# ---------------------------------------------------------------------------

def google_transport():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "users/me/profile" in url:
            return httpx.Response(200, json={"emailAddress": "alice@acme.example"})
        if "oauth2.googleapis.com/token" in url:
            return httpx.Response(200, json={"access_token": "tok-google", "refresh_token": "r-google"})
        if "/messages" in url and "messages/" not in url:
            q = request.url.params.get("q", "")
            if "after:" in q:
                return httpx.Response(200, json={"messages": [{"id": "m3"}]})
            return httpx.Response(200, json={"messages": [{"id": "m1"}, {"id": "m2"}]})
        if "messages/m1" in url:
            return httpx.Response(200, json={"payload": {"headers": [
                {"name": "Subject", "value": "Retention fell in Q3"},
                {"name": "From", "value": "support@acme.example"},
                {"name": "Date", "value": "2026-12-01T10:00:00Z"}],
                "body": {"data": _b64("Retention dropped to 96.6 percent in Q3 because support was slow.")}}})
        if "messages/m2" in url:
            return httpx.Response(200, json={"payload": {"headers": [
                {"name": "Subject", "value": "Q3 pricing note"},
                {"name": "From", "value": "sales@acme.example"},
                {"name": "Date", "value": "2026-12-02T10:00:00Z"}],
                "body": {"data": _b64("The Pro tier price is under review.")}}})
        if "messages/m3" in url:
            return httpx.Response(200, json={"payload": {"headers": [
                {"name": "Subject", "value": "Retention recovered in Q4"},
                {"name": "From", "value": "support@acme.example"},
                {"name": "Date", "value": "2026-12-05T10:00:00Z"}],
                "body": {"data": _b64("Retention recovered to 98.1 percent in Q4.")}}})
        if "/drive/v3/files" in url and "alt=media" not in url:
            if request.url.params.get("q"):
                return httpx.Response(200, json={"files": []})
            return httpx.Response(200, json={"files": [
                {"id": "d1", "name": "handbook.txt", "mimeType": "text/plain",
                 "modifiedTime": "2026-12-01T09:00:00Z"}]})
        if "alt=media" in url:
            return httpx.Response(200, text="Acme handbook: annual leave is 20 days.")
        return httpx.Response(404, json={"error": "not found: " + url})
    return httpx.MockTransport(handler)


def microsoft_transport():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/v1.0/me"):
            return httpx.Response(200, json={"displayName": "Alice", "mail": "alice@acme.example"})
        if "oauth2/v2.0/token" in url:
            return httpx.Response(200, json={"access_token": "tok-ms", "refresh_token": "r-ms"})
        if "/me/messages" in url:
            return httpx.Response(200, json={"value": [
                {"id": "o1", "subject": "Retention fell in Q3",
                 "from": {"emailAddress": {"address": "support@acme.example"}},
                 "receivedDateTime": "2026-12-01T10:00:00Z",
                 "body": {"content": "Retention dropped to 96.6 percent in Q3."}},
                {"id": "o2", "subject": "Budget approved",
                 "from": {"emailAddress": {"address": "finance@acme.example"}},
                 "receivedDateTime": "2026-12-02T10:00:00Z",
                 "body": {"content": "The Q4 budget was approved."}}]})
        if "/drive/root/children" in url:
            return httpx.Response(200, json={"value": [
                {"id": "f1", "name": "policy.docx", "lastModifiedDateTime": "2026-12-01T09:00:00Z"}]})
        return httpx.Response(404, json={"error": "not found: " + url})
    return httpx.MockTransport(handler)


def slack_transport():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "auth.test" in url:
            return httpx.Response(200, json={"ok": True, "user": "brain-bot", "team": "Acme"})
        if "oauth.v2.access" in url:
            return httpx.Response(200, json={"ok": True, "access_token": "xoxb-slack",
                                             "team": {"id": "T1", "name": "Acme"}})
        if "conversations.list" in url:
            return httpx.Response(200, json={"ok": True, "channels": [
                {"id": "C1", "name": "general"}]})
        if "conversations.history" in url:
            if request.url.params.get("oldest"):
                return httpx.Response(200, json={"ok": True, "messages": []})
            return httpx.Response(200, json={"ok": True, "messages": [
                {"ts": "1700000001.000000", "user": "U1", "text": "Retention dropped to 96.6 percent in Q3."},
                {"ts": "1700000002.000000", "user": "U2", "text": "Support hiring is approved."}]})
        if "chat.postMessage" in url:
            return httpx.Response(200, json={"ok": True, "ts": "1700000003.000000"})
        return httpx.Response(404, json={"ok": False, "error": "not found"})
    return httpx.MockTransport(handler)


def github_transport(rate_limit_repos: int = 0):
    state = {"repos_calls": 0}
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "login/oauth/access_token" in url:
            return httpx.Response(200, json={"access_token": "gho-test", "token_type": "bearer"})
        if url.rstrip("/").endswith("/user"):
            return httpx.Response(200, json={"login": "alice", "id": 1})
        if "/user/repos" in url:
            state["repos_calls"] += 1
            if state["repos_calls"] <= rate_limit_repos:
                return httpx.Response(429, headers={"Retry-After": "0"}, json={"message": "rate limited"})
            return httpx.Response(200, json=[{"full_name": "acme/web", "updated_at": "2026-12-01T00:00:00Z"}])
        if "/repos/acme/web/issues" in url and request.method == "GET":
            if request.url.params.get("since"):
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=[
                {"number": 42, "title": "Retention drop investigation", "body": "Retention fell to 96.6 percent in Q3.",
                 "state": "open", "labels": [{"name": "bug"}], "updated_at": "2026-12-01T10:00:00Z"},
                {"number": 43, "title": "Fix onboarding flow", "body": "New users drop off at step 2.",
                 "state": "open", "labels": [], "updated_at": "2026-12-02T10:00:00Z"}])
        if "/repos/acme/web/issues" in url and request.method == "POST":
            return httpx.Response(201, json={"id": 99, "number": 7, "title": "created"})
        return httpx.Response(404, json={"message": "not found: " + url})
    return httpx.MockTransport(handler)


def _setup(client, token="tok"):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    return u, ws


def _store_token(client, u, ws, provider, transport):
    from app import connectors as conn_mod
    conn_mod.set_test_transport(provider, transport)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/{provider}/token",
                    json={"access_token": "tok-" + provider},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code in (200, 201), r.text
    assert r.json()["status"] == "connected"


# ---------------------------------------------------------------------------
# Registry / honest status
# ---------------------------------------------------------------------------

def test_sync_without_credentials_fails_honestly(client):
    u, ws = _setup(client)
    for provider in ("google_workspace", "microsoft365", "slack", "github"):
        r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/{provider}/sync?mode=sync",
                        headers=auth_headers(u["access_token"]))
        assert r.status_code == 401, (provider, r.text)
        assert "credential" in r.text.lower()
    # Planned-only provider: 501, not a fake sync.
    r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/jira/sync?mode=sync",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 501


def test_oauth_start_without_client_is_not_configured(client):
    u, ws = _setup(client)
    r = client.get(f"/api/v1/workspaces/{ws['id']}/integrations/google_workspace/oauth/start",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 400
    assert "client" in r.text.lower()


def test_oauth_start_returns_real_provider_url(client):
    u, ws = _setup(client)
    for provider, needle in (("google_workspace", "accounts.google.com"),
                             ("microsoft365", "login.microsoftonline.com"),
                             ("slack", "slack.com/oauth"),
                             ("github", "github.com/login/oauth")):
        r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/connect",
                        json={"provider": provider, "client_id": "cid-" + provider,
                              "client_secret": "csec-" + provider},
                        headers=auth_headers(u["access_token"]))
        assert r.status_code == 201 and r.json()["status"] == "disconnected", r.text
        r = client.get(f"/api/v1/workspaces/{ws['id']}/integrations/{provider}/oauth/start",
                       headers=auth_headers(u["access_token"]))
        assert r.status_code == 200, r.text
        assert needle in r.json()["authorization_url"], r.json()


def test_oauth_callback_exchanges_code_and_verifies(client):
    from app import connectors as conn_mod
    u, ws = _setup(client)
    for provider, transport in (("google_workspace", google_transport()),
                                ("slack", slack_transport())):
        conn_mod.set_test_transport(provider, transport)
        r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/connect",
                        json={"provider": provider, "client_id": "cid", "client_secret": "csec"},
                        headers=auth_headers(u["access_token"]))
        assert r.status_code == 201
        state = conn_mod.sign_state({"workspace_id": ws["id"], "user_id": u["user_id"],
                                     "provider": provider, "nonce": "n1"})
        r = client.get(f"/api/v1/webhooks/oauth/{provider}/callback?code=code123&state={state}")
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "connected"
    r = client.get(f"/api/v1/workspaces/{ws['id']}/integrations",
                   headers=auth_headers(u["access_token"]))
    by_provider = {i["provider"]: i for i in r.json()}
    assert by_provider["google_workspace"]["status"] == "connected"
    assert by_provider["google_workspace"]["has_token"] is True


def test_oauth_callback_tampered_state_rejected(client):
    from app import connectors as conn_mod
    u, ws = _setup(client)
    conn_mod.set_test_transport("github", github_transport())
    state = conn_mod.sign_state({"workspace_id": ws["id"], "user_id": u["user_id"],
                                 "provider": "github", "nonce": "n1"})
    bad = state[:-3] + "xyz"
    r = client.get(f"/api/v1/webhooks/oauth/github/callback?code=x&state={bad}")
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# Sync: real parsing, dedup, incremental cursor, searchability
# ---------------------------------------------------------------------------

def test_google_sync_ingests_and_is_searchable(client):
    u, ws = _setup(client)
    _store_token(client, u, ws, "google_workspace", google_transport())
    r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/google_workspace/sync?mode=sync",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    assert r.json()["fetched"] == 3 and r.json()["new"] == 3, r.json()  # 2 emails + 1 file
    docs = client.get(f"/api/v1/workspaces/{ws['id']}/documents",
                      headers=auth_headers(u["access_token"])).json()
    assert any("Retention_fell_in_Q3" in d["filename"] for d in docs)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": "Why did customer retention drop in Q3?"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert any("google_workspace" in c["document_name"] for c in r.json()["citations"])


def test_incremental_sync_only_fetches_new_items(client):
    u, ws = _setup(client)
    _store_token(client, u, ws, "google_workspace", google_transport())
    h = auth_headers(u["access_token"])
    r1 = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/google_workspace/sync?mode=sync", headers=h)
    assert r1.json()["new"] == 3
    r2 = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/google_workspace/sync?mode=sync", headers=h)
    assert r2.status_code == 200, r2.text
    assert r2.json()["fetched"] == 1 and r2.json()["new"] == 1, r2.json()  # only m3
    r3 = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/google_workspace/sync?mode=sync", headers=h)
    assert r3.json()["new"] == 0, r3.json()  # duplicates are skipped, not re-ingested
    logs = client.get(f"/api/v1/workspaces/{ws['id']}/integrations/google_workspace/sync-logs", headers=h).json()
    assert len(logs) == 3 and logs[0]["status"] == "done"


def test_microsoft_and_slack_and_github_sync(client):
    u, ws = _setup(client)
    h = auth_headers(u["access_token"])
    for provider, transport, expect_new in (
            ("microsoft365", microsoft_transport(), 3),
            ("slack", slack_transport(), 2),
            ("github", github_transport(), 2)):
        _store_token(client, u, ws, provider, transport)
        r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/{provider}/sync?mode=sync", headers=h)
        assert r.status_code == 200, (provider, r.text)
        assert r.json()["new"] == expect_new, (provider, r.json())


def test_rate_limit_retries_then_succeeds(client):
    u, ws = _setup(client)
    _store_token(client, u, ws, "github", github_transport(rate_limit_repos=2))
    r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/github/sync?mode=sync",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text  # 429 twice, then success via tenacity
    assert r.json()["new"] == 2


def test_sync_failure_logged_and_status_error(client):
    def failing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "upstream down"})
    u, ws = _setup(client)
    _store_token(client, u, ws, "slack", slack_transport())
    from app import connectors as conn_mod
    conn_mod.set_test_transport("slack", httpx.MockTransport(failing))
    r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/slack/sync?mode=sync",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 502, r.text
    logs = client.get(f"/api/v1/workspaces/{ws['id']}/integrations/slack/sync-logs",
                      headers=auth_headers(u["access_token"])).json()
    assert logs and logs[0]["status"] == "error"


def test_disconnect_revokes_credentials(client):
    u, ws = _setup(client)
    h = auth_headers(u["access_token"])
    _store_token(client, u, ws, "github", github_transport())
    r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/github/disconnect", headers=h)
    assert r.status_code == 200 and r.json()["credentials_revoked"] >= 1, r.text
    r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/github/sync?mode=sync", headers=h)
    assert r.status_code == 401
    items = client.get(f"/api/v1/workspaces/{ws['id']}/integrations", headers=h).json()
    assert {i["provider"]: i["status"] for i in items}["github"] == "disconnected"


def test_cross_tenant_cannot_sync(client):
    u, ws = _setup(client)
    other = make_user(client, email="outsider@example.com")
    r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/slack/sync?mode=sync",
                    headers=auth_headers(other["access_token"]))
    assert r.status_code in (403, 404)


def test_async_sync_enqueues_worker_job(client):
    from app import worker as worker_mod
    u, ws = _setup(client)
    h = auth_headers(u["access_token"])
    _store_token(client, u, ws, "slack", slack_transport())
    worker_mod.ensure_worker_started()
    try:
        r = client.post(f"/api/v1/workspaces/{ws['id']}/integrations/slack/sync", headers=h)
        assert r.status_code == 200 and r.json()["job_id"], r.text
        import time
        done = None
        for _ in range(40):
            job = client.get(f"/api/v1/workspaces/{ws['id']}/jobs/{r.json()['job_id']}", headers=h).json()
            if job["status"] in ("done", "failed", "dead_letter"):
                done = job
                break
            time.sleep(0.25)
        assert done is not None and done["status"] == "done", done
        assert done["result"]["new"] == 2
    finally:
        worker_mod.stop_worker()


# ---------------------------------------------------------------------------
# Webhooks: signature verification
# ---------------------------------------------------------------------------

def _slack_sig(secret, ts, body: bytes) -> str:
    base = f"v0:{ts}:".encode() + body
    return "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()


def test_slack_webhook_bad_signature_rejected(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "SLACK_SIGNING_SECRET", "whsec-test")
    body = json.dumps({"type": "event_callback", "event": {"type": "message", "text": "hi"}}).encode()
    r = client.post("/api/v1/webhooks/slack", content=body,
                    headers={"X-Slack-Signature": "v0=bad", "X-Slack-Request-Timestamp": "1700000000"})
    assert r.status_code == 401


def test_slack_webhook_good_signature_and_challenge(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "SLACK_SIGNING_SECRET", "whsec-test")
    body = json.dumps({"type": "url_verification", "challenge": "abc123"}).encode()
    ts = str(1700000000)
    # Timestamp check uses "now" — use a fresh timestamp instead.
    import time
    ts = str(int(time.time()))
    sig = _slack_sig("whsec-test", ts, body)
    r = client.post("/api/v1/webhooks/slack", content=body,
                    headers={"X-Slack-Signature": sig, "X-Slack-Request-Timestamp": ts})
    assert r.status_code == 200 and r.json()["challenge"] == "abc123", r.text


def test_github_webhook_bad_and_good_signature(client, monkeypatch):
    import time
    from app.config import settings
    monkeypatch.setattr(settings, "GITHUB_WEBHOOK_SECRET", "ghsec-test")
    body = json.dumps({"action": "opened", "issue": {"id": 1, "title": "x"}}).encode()
    bad = "sha256=" + "0" * 64
    r = client.post("/api/v1/webhooks/github", content=body,
                    headers={"X-Hub-Signature-256": bad, "X-GitHub-Event": "issues"})
    assert r.status_code == 401
    good = "sha256=" + hmac.new(b"ghsec-test", body, hashlib.sha256).hexdigest()
    r = client.post("/api/v1/webhooks/github", content=body,
                    headers={"X-Hub-Signature-256": good, "X-GitHub-Event": "issues"})
    assert r.status_code == 200 and r.json()["ok"] is True, r.text


# ---------------------------------------------------------------------------
# Approval-gated external posts (Slack / GitHub) via the tool broker
# ---------------------------------------------------------------------------

def test_slack_post_and_github_issue_require_approval_then_execute(client):
    from app import connectors as conn_mod
    from app import tools as tools_mod
    from app.database import SessionLocal
    u, ws = _setup(client)
    h = auth_headers(u["access_token"])
    _store_token(client, u, ws, "slack", slack_transport())
    _store_token(client, u, ws, "github", github_transport())
    db = SessionLocal()
    try:
        res = tools_mod.execute_tool(db, ws["id"], u["user_id"], "slack_post_message",
                                     {"channel": "C1", "text": "Retention update"})
        assert res["status"] == "approval_required"
        ap = res["approval_id"]
        res2 = tools_mod.execute_tool(db, ws["id"], u["user_id"], "github_create_issue",
                                      {"repo": "acme/web", "title": "Retention bug"})
        assert res2["status"] == "approval_required"
        ap2 = res2["approval_id"]
    finally:
        db.close()
    for approval_id, expect in ((ap, "slack"), (ap2, "github")):
        rr = client.post(f"/api/v1/workspaces/{ws['id']}/admin/approvals/{approval_id}",
                         json={"decision": "approve"}, headers=h)
        assert rr.status_code == 200, rr.text
        ex = rr.json().get("execution") or {}
        assert ex.get("status") == "executed" and ex.get("verified") is True, rr.json()
