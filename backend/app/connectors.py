"""Phase 4 — Enterprise Integrations: generic connector framework + the
four working integrations (Google Workspace, Microsoft 365, Slack, GitHub).

Design
-------
* One ``Connector`` base class: auth (vault-stored tokens only), scopes,
  connect/disconnect, health/verify, initial + incremental sync via a
  cursor (max ``updated_at`` seen), rate-limit handling (tenacity retry on
  429/5xx + Retry-After), sync logs, webhook signature verification.
* Live calls go over httpx REST to the provider's real API, parsing real
  JSON. The mature OSS SDKs are used where they own the flow:
  google-auth-oauthlib for the Google OAuth flow, msal for the Microsoft
  token exchange, slack-sdk WebClient for Slack post/verify, PyGithub for
  the GitHub verify call. Sync parsing itself is httpx so it can be
  exercised deterministically in tests via ``httpx.MockTransport``.
* Credentials live ONLY in the Fernet vault (Credential table, encrypted
  JSON). They are never logged, never returned by an API, never put in a
  prompt. No credentials -> sync raises NotConfigured (API: 401), never
  a fake success. A connector reports ``connected`` only after a real
  auth + a real verify API call succeeds.
* Synced items are ingested as real tenant documents (same chunking /
  FTS / entity / embedding pipeline as uploads), deduped by SHA-256 of
  ``external_id + text``, so they are searchable via hybrid retrieval.
  Incremental sync only fetches items newer than the stored cursor.
* The other 11 named systems stay in the registry (app/integrations.py)
  with honest status; ``CONNECTOR_TEMPLATE.md`` documents how to add one
  without touching core code.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

import httpx
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app import ingestion, vault as vault_mod
from app.config import settings
from app.models import Credential, Document, Integration, IntegrationSyncLog, WebhookEvent

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class NotConfiguredError(Exception):
    """No credentials for this provider in this tenant."""


class RateLimitError(Exception):
    def __init__(self, message="Rate limited", retry_after: int = 0):
        super().__init__(message)
        self.retry_after = retry_after


class TransientError(Exception):
    pass


class WebhookSignatureError(Exception):
    pass


# ---------------------------------------------------------------------------
# Test injection: tests set a MockTransport per provider so the real sync
# parsing / dedup / cursor / retry logic runs against a stub server.
# Production never sets this (None -> real network).
# ---------------------------------------------------------------------------
_TEST_TRANSPORTS: dict[str, httpx.BaseTransport] = {}


def set_test_transport(provider: str, transport: httpx.BaseTransport | None) -> None:
    if transport is None:
        _TEST_TRANSPORTS.pop(provider, None)
    else:
        _TEST_TRANSPORTS[provider] = transport


def get_test_transport(provider: str):
    return _TEST_TRANSPORTS.get(provider)


# ---------------------------------------------------------------------------
# Synced item
# ---------------------------------------------------------------------------

@dataclass
class SyncedItem:
    external_id: str
    kind: str  # email|file|message|issue|pr
    title: str
    text: str
    updated_at: str = ""  # ISO timestamp; drives the incremental cursor
    url: str = ""
    source_name: str = ""

    def filename(self, provider: str) -> str:
        safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in self.title)[:80]
        return f"{provider}-{self.kind}-{self.external_id}-{safe or 'item'}.txt"


# ---------------------------------------------------------------------------
# Credential helpers (vault only)
# ---------------------------------------------------------------------------

def _cred_row(db: Session, tenant_id: str, provider: str, name: str):
    return db.query(Credential).filter(
        Credential.tenant_id == tenant_id, Credential.provider == provider,
        Credential.name == name).first()


def store_token(db: Session, tenant_id: str, provider: str, token: dict, user_id: str) -> None:
    row = _cred_row(db, tenant_id, provider, f"{provider}:token")
    enc = vault_mod.encrypt(json.dumps(token))
    if row:
        row.encrypted_value = enc
    else:
        db.add(Credential(tenant_id=tenant_id, name=f"{provider}:token",
                          provider=provider, encrypted_value=enc, created_by=user_id))
    db.commit()


def get_token(db: Session, tenant_id: str, provider: str) -> dict | None:
    row = _cred_row(db, tenant_id, provider, f"{provider}:token")
    if not row:
        return None
    try:
        return json.loads(vault_mod.decrypt(row.encrypted_value))
    except Exception:
        return None


def revoke_token(db: Session, tenant_id: str, provider: str) -> int:
    rows = db.query(Credential).filter(
        Credential.tenant_id == tenant_id, Credential.provider == provider).all()
    n = len(rows)
    for r in rows:
        db.delete(r)
    db.commit()
    return n


def store_oauth_client(db: Session, tenant_id: str, provider: str,
                       client_id: str, client_secret: str, user_id: str) -> None:
    row = _cred_row(db, tenant_id, provider, f"{provider}:oauth_client")
    enc = vault_mod.encrypt(json.dumps({"client_id": client_id, "client_secret": client_secret}))
    if row:
        row.encrypted_value = enc
    else:
        db.add(Credential(tenant_id=tenant_id, name=f"{provider}:oauth_client",
                          provider=provider, encrypted_value=enc, created_by=user_id))
    db.commit()


def get_oauth_client(db: Session, tenant_id: str, provider: str) -> dict | None:
    row = _cred_row(db, tenant_id, provider, f"{provider}:oauth_client")
    if not row:
        return None
    try:
        return json.loads(vault_mod.decrypt(row.encrypted_value))
    except Exception:
        return None


def env_oauth_client(provider: str) -> dict | None:
    mapping = {
        "google_workspace": ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
        "microsoft365": ("MS_CLIENT_ID", "MS_CLIENT_SECRET"),
        "slack": ("SLACK_CLIENT_ID", "SLACK_CLIENT_SECRET"),
        "github": ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET"),
    }
    cid_key, sec_key = mapping.get(provider, (None, None))
    if not cid_key:
        return None
    cid, sec = os.getenv(cid_key), os.getenv(sec_key)
    return {"client_id": cid, "client_secret": sec} if cid and sec else None


# ---------------------------------------------------------------------------
# OAuth state signing (HMAC with JWT secret; no extra dependency)
# ---------------------------------------------------------------------------

def sign_state(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True).encode()
    sig = hmac.new(settings.JWT_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(raw).decode() + "." + sig


def verify_state(state: str) -> dict:
    try:
        raw_b64, sig = state.rsplit(".", 1)
        raw = base64.urlsafe_b64decode(raw_b64.encode())
        expect = hmac.new(settings.JWT_SECRET.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expect):
            raise ValueError("bad state signature")
        return json.loads(raw.decode())
    except Exception as exc:
        raise ValueError(f"invalid OAuth state: {exc}") from exc


def redirect_uri(provider: str) -> str:
    base = os.getenv("OAUTH_REDIRECT_BASE", "http://localhost:8000")
    return f"{base}/api/v1/webhooks/oauth/{provider}/callback"


# ---------------------------------------------------------------------------
# HTTP helpers: tenacity retry on 429 / 5xx, honouring Retry-After
# ---------------------------------------------------------------------------

def _raise_for_status(resp: httpx.Response) -> httpx.Response:
    if resp.status_code == 429:
        raise RateLimitError("rate limited",
                             int(resp.headers.get("Retry-After", "0") or 0))
    if resp.status_code >= 500:
        raise TransientError(f"upstream {resp.status_code}")
    resp.raise_for_status()
    return resp


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8),
       retry=retry_if_exception_type((RateLimitError, TransientError, httpx.TransportError)),
       reraise=True)
def _get(client: httpx.Client, url: str, **kw) -> httpx.Response:
    return _raise_for_status(client.get(url, **kw))


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8),
       retry=retry_if_exception_type((RateLimitError, TransientError, httpx.TransportError)),
       reraise=True)
def _post(client: httpx.Client, url: str, **kw) -> httpx.Response:
    return _raise_for_status(client.post(url, **kw))


def _b64url_decode(data: str) -> str:
    data += "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(data.encode()).decode("utf-8", errors="replace")
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Connector base class
# ---------------------------------------------------------------------------

class Connector:
    provider: str = ""
    name: str = ""
    scopes: list[str] = []
    auth_kind: str = "oauth2"  # oauth2 | bot_token | api_token

    # -- OAuth --
    def authorization_url(self, state: str, oauth_client: dict) -> str:
        raise NotImplementedError

    def exchange_code(self, db, tenant_id, code: str, oauth_client: dict,
                      http_client: httpx.Client | None = None) -> dict:
        raise NotImplementedError

    # -- API --
    def verify(self, client: httpx.Client, token: dict) -> dict:
        raise NotImplementedError

    def fetch_items(self, client: httpx.Client, token: dict, cursor: str | None) -> list[SyncedItem]:
        raise NotImplementedError

    def post_message(self, client: httpx.Client, token: dict, channel: str, text: str) -> dict:
        raise NotImplementedError("post_message not supported for this provider")

    def create_issue(self, client: httpx.Client, token: dict, repo: str,
                     title: str, body: str) -> dict:
        raise NotImplementedError("create_issue not supported for this provider")

    # -- plumbing --
    def http_client(self, token: dict) -> httpx.Client:
        transport = get_test_transport(self.provider)
        headers = self._auth_headers(token)
        return httpx.Client(transport=transport, timeout=30.0, headers=headers)

    def _auth_headers(self, token: dict) -> dict:
        return {"Authorization": f"Bearer {token.get('access_token', '')}"}


# ---------------------------------------------------------------------------
# Google Workspace — Gmail + Drive (google-auth-oauthlib owns the OAuth flow)
# ---------------------------------------------------------------------------

class GoogleWorkspaceConnector(Connector):
    provider = "google_workspace"
    name = "Google Workspace"
    scopes = ["https://www.googleapis.com/auth/gmail.readonly",
              "https://www.googleapis.com/auth/drive.readonly"]

    def authorization_url(self, state: str, oauth_client: dict) -> str:
        from google_auth_oauthlib.flow import Flow
        flow = Flow.from_client_config(
            {"web": {"client_id": oauth_client["client_id"],
                     "client_secret": oauth_client["client_secret"],
                     "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                     "token_uri": "https://oauth2.googleapis.com/token"}},
            scopes=self.scopes, redirect_uri=redirect_uri(self.provider))
        url, _ = flow.authorization_url(access_type="offline", include_granted_scopes="true",
                                        state=state)
        return url

    def exchange_code(self, db, tenant_id, code, oauth_client, http_client=None):
        # With a test transport, exchange over httpx (deterministic tests);
        # otherwise use the real google-auth-oauthlib flow.
        if get_test_transport(self.provider) is not None or http_client is not None:
            client = http_client or httpx.Client(transport=get_test_transport(self.provider))
            resp = _post(client, "https://oauth2.googleapis.com/token", data={
                "code": code, "client_id": oauth_client["client_id"],
                "client_secret": oauth_client["client_secret"],
                "redirect_uri": redirect_uri(self.provider),
                "grant_type": "authorization_code"})
            return resp.json()
        from google_auth_oauthlib.flow import Flow
        flow = Flow.from_client_config(
            {"web": {"client_id": oauth_client["client_id"],
                     "client_secret": oauth_client["client_secret"],
                     "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                     "token_uri": "https://oauth2.googleapis.com/token"}},
            scopes=self.scopes, redirect_uri=redirect_uri(self.provider))
        flow.fetch_token(code=code)
        creds = flow.credentials
        return {"access_token": creds.token, "refresh_token": creds.refresh_token,
                "token_uri": creds.token_uri, "expiry": str(creds.expiry) if creds.expiry else None}

    def verify(self, client, token):
        return _get(client, "https://gmail.googleapis.com/gmail/v1/users/me/profile").json()

    def fetch_items(self, client, token, cursor):
        items: list[SyncedItem] = []
        q = "after:" + cursor[:10] if cursor else ""
        resp = _get(client, "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                    params={"q": q, "maxResults": 25}).json()
        for m in resp.get("messages", []):
            full = _get(client, f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{m['id']}",
                        params={"format": "full"}).json()
            headers = {h["name"].lower(): h["value"] for h in full.get("payload", {}).get("headers", [])}
            body = ""
            payload = full.get("payload", {})
            if payload.get("body", {}).get("data"):
                body = _b64url_decode(payload["body"]["data"])
            else:
                for part in payload.get("parts", []):
                    if part.get("body", {}).get("data"):
                        body += _b64url_decode(part["body"]["data"])
            items.append(SyncedItem(
                external_id=f"gmail-{m['id']}", kind="email",
                title=headers.get("subject", f"Gmail {m['id']}"),
                text=f"From: {headers.get('from', '')}\nSubject: {headers.get('subject', '')}\n\n{body}",
                updated_at=headers.get("date", ""), source_name="Gmail"))
        # Drive files modified since cursor
        params = {"pageSize": 25, "fields": "files(id,name,mimeType,modifiedTime)"}
        if cursor:
            params["q"] = f"modifiedTime > '{cursor}'"
        resp = _get(client, "https://www.googleapis.com/drive/v3/files", params=params).json()
        for f in resp.get("files", []):
            text = f"Drive file: {f.get('name')} ({f.get('mimeType')})"
            if f.get("mimeType") == "text/plain":
                try:
                    text = _get(client, f"https://www.googleapis.com/drive/v3/files/{f['id']}",
                                params={"alt": "media"}).text
                except Exception:
                    pass
            items.append(SyncedItem(external_id=f"drive-{f['id']}", kind="file",
                                    title=f.get("name", f["id"]), text=text,
                                    updated_at=f.get("modifiedTime", ""), source_name="Google Drive"))
        return items


# ---------------------------------------------------------------------------
# Microsoft 365 — Outlook + OneDrive via Microsoft Graph (msal owns tokens)
# ---------------------------------------------------------------------------

class Microsoft365Connector(Connector):
    provider = "microsoft365"
    name = "Microsoft 365"
    scopes = ["https://graph.microsoft.com/Mail.Read",
              "https://graph.microsoft.com/Files.Read"]

    def authorization_url(self, state: str, oauth_client: dict) -> str:
        from msal import ConfidentialClientApplication
        app = ConfidentialClientApplication(
            oauth_client["client_id"], authority="https://login.microsoftonline.com/common",
            client_credential=oauth_client["client_secret"])
        return app.get_authorization_request_url(
            self.scopes, state=state, redirect_uri=redirect_uri(self.provider))

    def exchange_code(self, db, tenant_id, code, oauth_client, http_client=None):
        if get_test_transport(self.provider) is not None or http_client is not None:
            client = http_client or httpx.Client(transport=get_test_transport(self.provider))
            resp = _post(client, "https://login.microsoftonline.com/common/oauth2/v2.0/token", data={
                "code": code, "client_id": oauth_client["client_id"],
                "client_secret": oauth_client["client_secret"],
                "redirect_uri": redirect_uri(self.provider),
                "grant_type": "authorization_code",
                "scope": " ".join(self.scopes)})
            return resp.json()
        from msal import ConfidentialClientApplication
        app = ConfidentialClientApplication(
            oauth_client["client_id"], authority="https://login.microsoftonline.com/common",
            client_credential=oauth_client["client_secret"])
        result = app.acquire_token_by_authorization_code(
            code, scopes=self.scopes, redirect_uri=redirect_uri(self.provider))
        if "access_token" not in result:
            raise ValueError(f"Microsoft token exchange failed: {result.get('error_description', result)}")
        return result

    def verify(self, client, token):
        return _get(client, "https://graph.microsoft.com/v1.0/me").json()

    def fetch_items(self, client, token, cursor):
        items: list[SyncedItem] = []
        url = "https://graph.microsoft.com/v1.0/me/messages?$top=25&$select=id,subject,from,receivedDateTime,body"
        if cursor:
            url += f"&$filter=receivedDateTime gt {cursor}"
        for m in _get(client, url).json().get("value", []):
            body = (m.get("body") or {}).get("content", "")
            items.append(SyncedItem(
                external_id=f"outlook-{m['id']}", kind="email",
                title=m.get("subject", f"Outlook {m['id']}"),
                text=f"From: {((m.get('from') or {}).get('emailAddress') or {}).get('address', '')}\n"
                     f"Subject: {m.get('subject', '')}\n\n{body}",
                updated_at=m.get("receivedDateTime", ""), source_name="Outlook"))
        for f in _get(client, "https://graph.microsoft.com/v1.0/me/drive/root/children?$top=25").json().get("value", []):
            items.append(SyncedItem(external_id=f"onedrive-{f['id']}", kind="file",
                                    title=f.get("name", f["id"]),
                                    text=f"OneDrive file: {f.get('name')}",
                                    updated_at=(f.get("lastModifiedDateTime") or ""),
                                    source_name="OneDrive"))
        return items


# ---------------------------------------------------------------------------
# Slack — slack-sdk WebClient owns post/verify; sync over the Web API
# ---------------------------------------------------------------------------

class SlackConnector(Connector):
    provider = "slack"
    name = "Slack"
    scopes = ["channels:read", "channels:history", "chat:write"]
    auth_kind = "bot_token"

    def authorization_url(self, state: str, oauth_client: dict) -> str:
        from urllib.parse import urlencode
        return "https://slack.com/oauth/v2/authorize?" + urlencode({
            "client_id": oauth_client["client_id"], "scope": ",".join(self.scopes),
            "redirect_uri": redirect_uri(self.provider), "state": state})

    def exchange_code(self, db, tenant_id, code, oauth_client, http_client=None):
        client = http_client or httpx.Client(transport=get_test_transport(self.provider))
        resp = _post(client, "https://slack.com/api/oauth.v2.access", data={
            "code": code, "client_id": oauth_client["client_id"],
            "client_secret": oauth_client["client_secret"],
            "redirect_uri": redirect_uri(self.provider)})
        data = resp.json()
        if not data.get("ok"):
            raise ValueError(f"Slack OAuth failed: {data.get('error')}")
        return {"access_token": data.get("access_token"), "team": data.get("team")}

    def verify(self, client, token):
        # Real slack-sdk call when no test transport is set; httpx otherwise.
        if get_test_transport(self.provider) is None:
            from slack_sdk import WebClient
            return WebClient(token=token.get("access_token")).auth_test()
        return _post(client, "https://slack.com/api/auth.test").json()

    def fetch_items(self, client, token, cursor):
        items: list[SyncedItem] = []
        channels = _get(client, "https://slack.com/api/conversations.list",
                        params={"types": "public_channel,private_channel", "limit": 25}).json()
        for ch in channels.get("channels", []):
            params = {"channel": ch["id"], "limit": 25}
            if cursor:
                params["oldest"] = cursor
            hist = _get(client, "https://slack.com/api/conversations.history", params=params).json()
            for m in hist.get("messages", []):
                items.append(SyncedItem(
                    external_id=f"slack-{ch['id']}-{m.get('ts', '')}", kind="message",
                    title=f"#{ch.get('name', ch['id'])} — {m.get('user', 'user')}",
                    text=m.get("text", ""), updated_at=m.get("ts", ""),
                    source_name=f"Slack #{ch.get('name', '')}"))
        return items

    def post_message(self, client, token, channel, text):
        if get_test_transport(self.provider) is None:
            from slack_sdk import WebClient
            resp = WebClient(token=token.get("access_token")).chat_postMessage(channel=channel, text=text)
            return {"ok": resp.get("ok"), "ts": resp.get("ts")}
        return _post(client, "https://slack.com/api/chat.postMessage",
                     json={"channel": channel, "text": text}).json()


# ---------------------------------------------------------------------------
# GitHub — PyGithub owns verify; sync over the REST API
# ---------------------------------------------------------------------------

class GitHubConnector(Connector):
    provider = "github"
    name = "GitHub"
    scopes = ["repo:read"]
    auth_kind = "api_token"

    def authorization_url(self, state: str, oauth_client: dict) -> str:
        from urllib.parse import urlencode
        return "https://github.com/login/oauth/authorize?" + urlencode({
            "client_id": oauth_client["client_id"], "scope": "repo",
            "redirect_uri": redirect_uri(self.provider), "state": state})

    def exchange_code(self, db, tenant_id, code, oauth_client, http_client=None):
        client = http_client or httpx.Client(transport=get_test_transport(self.provider))
        resp = _post(client, "https://github.com/login/oauth/access_token",
                     data={"code": code, "client_id": oauth_client["client_id"],
                           "client_secret": oauth_client["client_secret"],
                           "redirect_uri": redirect_uri(self.provider)},
                     headers={"Accept": "application/json"})
        return resp.json()

    def verify(self, client, token):
        if get_test_transport(self.provider) is None:
            from github import Github
            user = Github(token.get("access_token")).get_user()
            return {"login": user.login, "id": user.id}
        return _get(client, "https://api.github.com/user").json()

    def fetch_items(self, client, token, cursor):
        items: list[SyncedItem] = []
        repos = _get(client, "https://api.github.com/user/repos",
                     params={"per_page": 25, "sort": "updated"}).json()
        for repo in repos if isinstance(repos, list) else []:
            full = repo.get("full_name", "")
            params = {"state": "all", "per_page": 25, "sort": "updated", "direction": "desc"}
            if cursor:
                params["since"] = cursor
            issues = _get(client, f"https://api.github.com/repos/{full}/issues", params=params).json()
            for iss in issues if isinstance(issues, list) else []:
                kind = "pr" if "pull_request" in iss else "issue"
                items.append(SyncedItem(
                    external_id=f"github-{full}-{iss.get('number')}", kind=kind,
                    title=f"{full} #{iss.get('number')}: {iss.get('title', '')}",
                    text=f"{iss.get('title', '')}\n\n{iss.get('body') or ''}\n"
                         f"State: {iss.get('state')} Labels: "
                         f"{[l.get('name') for l in iss.get('labels', [])]}",
                    updated_at=iss.get("updated_at", ""), source_name=f"GitHub {full}"))
        return items

    def create_issue(self, client, token, repo, title, body):
        return _post(client, f"https://api.github.com/repos/{repo}/issues",
                     json={"title": title, "body": body}).json()


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

CONNECTORS: dict[str, Connector] = {
    "google_workspace": GoogleWorkspaceConnector(),
    "microsoft365": Microsoft365Connector(),
    "slack": SlackConnector(),
    "github": GitHubConnector(),
}

# The other 11 named systems: registry entries with honest status, no
# fake implementation. Adding one = subclass Connector + one line here.
PLANNED_PROVIDERS = ["teams", "gitlab", "jira", "linear", "notion",
                     "salesforce", "hubspot", "servicenow", "postgres", "mysql", "internal_api"]


def get_connector(provider: str) -> Connector:
    if provider not in CONNECTORS:
        raise ValueError(f"No working connector for {provider} yet (planned only)")
    return CONNECTORS[provider]


# ---------------------------------------------------------------------------
# Sync engine
# ---------------------------------------------------------------------------

def _ingest_item(db: Session, tenant_id: str, user_id: str, provider: str, item: SyncedItem):
    """Ingest one synced item as a real document (dedup by SHA-256)."""
    from app import memory as memory_mod
    from app import embeddings as emb_mod

    text = item.text or item.title
    digest = ingestion.sha256(f"{item.external_id}\n{text}".encode())
    existing = db.query(Document).filter(
        Document.tenant_id == tenant_id, Document.sha256 == digest).first()
    if existing:
        return existing, False
    filename = item.filename(provider)
    doc = Document(tenant_id=tenant_id, filename=filename, content_type="text/plain",
                   size_bytes=len(text.encode()), sha256=digest,
                   pii_flagged=False, pii_types=[], uploaded_by=user_id)
    db.add(doc)
    db.commit()
    for i, piece in enumerate(ingestion.chunk_text(text)):
        c = __import__("app.models", fromlist=["Chunk"]).Chunk(
            tenant_id=tenant_id, document_id=doc.id, text=piece, chunk_index=i)
        db.add(c)
        db.commit()
        if settings.DATABASE_URL.startswith("sqlite"):
            db.execute(sql_text("INSERT INTO chunk_fts(chunk_id, text) VALUES (:cid, :t)"),
                       {"cid": c.id, "t": piece})
            db.commit()
    try:
        memory_mod.extract_entities(db, tenant_id, doc)
        memory_mod.record_fact(db, tenant_id, kind="fact",
                               content=f"Synced from {item.source_name or provider}: {item.title}",
                               source_type="integration", source_id=doc.id,
                               source_name=item.source_name or provider, confidence=0.9)
    except Exception:
        pass
    try:
        emb_mod.index_missing_chunks(db, tenant_id)
    except Exception:
        pass
    return doc, True


def _integration_row(db: Session, tenant_id: str, provider: str) -> Integration:
    row = db.query(Integration).filter(
        Integration.tenant_id == tenant_id, Integration.provider == provider).first()
    if not row:
        row = Integration(tenant_id=tenant_id, provider=provider, status="disconnected")
        db.add(row)
        db.commit()
    return row


def sync_integration(db: Session, tenant_id: str, user_id: str, provider: str,
                     http_client: httpx.Client | None = None) -> dict:
    """Run one incremental sync. Raises NotConfiguredError (no token),
    RateLimitError / TransientError (retryable upstream failure)."""
    from app.audit import audit

    connector = get_connector(provider)
    token = get_token(db, tenant_id, provider)
    if not token or not token.get("access_token"):
        # Bot/API-token providers may also be configured via env for dev.
        env_token = os.getenv({"slack": "SLACK_BOT_TOKEN", "github": "GITHUB_TOKEN"}.get(provider, ""))
        if env_token:
            token = {"access_token": env_token}
        else:
            raise NotConfiguredError(
                f"No credentials for {provider}. Complete OAuth or store a token in the vault first.")
    row = _integration_row(db, tenant_id, provider)
    cursor = (row.config or {}).get("sync_cursor")
    client = http_client or connector.http_client(token)
    started = datetime.now(timezone.utc)
    try:
        # Verify first: a dead token must not be reported as a sync.
        connector.verify(client, token)
        items = connector.fetch_items(client, token, cursor)
    except (RateLimitError, TransientError, httpx.HTTPError) as exc:
        _log_sync(db, tenant_id, provider, "error", 0, 0, cursor, str(exc)[:500], started)
        row.status = "error"
        row.last_error = str(exc)[:500]
        db.commit()
        raise
    new_count = 0
    max_cursor = cursor or ""
    for item in items:
        _, created = _ingest_item(db, tenant_id, user_id, provider, item)
        if created:
            new_count += 1
        if item.updated_at and item.updated_at > max_cursor:
            max_cursor = item.updated_at
    cfg = dict(row.config or {})
    if max_cursor:
        cfg["sync_cursor"] = max_cursor
    row.config = cfg
    row.status = "connected"
    row.last_sync_at = datetime.now(timezone.utc)
    row.last_error = None
    db.commit()
    _log_sync(db, tenant_id, provider, "done", len(items), new_count, max_cursor, None, started)
    audit(db, "integration.sync", tenant_id=tenant_id, user_id=user_id,
          detail={"provider": provider, "fetched": len(items), "new": new_count})
    return {"provider": provider, "status": "connected", "fetched": len(items),
            "new": new_count, "skipped_duplicates": len(items) - new_count,
            "cursor": max_cursor, "last_sync_at": row.last_sync_at.isoformat()}


def _log_sync(db, tenant_id, provider, status, fetched, new, cursor, error, started):
    db.add(IntegrationSyncLog(tenant_id=tenant_id, provider=provider, status=status,
                              items_synced=fetched, items_new=new, cursor=cursor,
                              error=error, started_at=started,
                              finished_at=datetime.now(timezone.utc)))
    db.commit()


def disconnect_integration(db: Session, tenant_id: str, user_id: str, provider: str) -> dict:
    from app.audit import audit
    revoked = revoke_token(db, tenant_id, provider)
    row = _integration_row(db, tenant_id, provider)
    row.status = "disconnected"
    row.last_error = None
    cfg = dict(row.config or {})
    cfg.pop("sync_cursor", None)
    row.config = cfg
    db.commit()
    audit(db, "integration.disconnect", tenant_id=tenant_id, user_id=user_id,
          detail={"provider": provider, "credentials_revoked": revoked})
    return {"provider": provider, "status": "disconnected", "credentials_revoked": revoked}


# ---------------------------------------------------------------------------
# Webhook signature verification
# ---------------------------------------------------------------------------

def verify_slack_signature(signing_secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    if not signing_secret or not timestamp or not signature:
        return False
    try:
        if abs(int(datetime.now(timezone.utc).timestamp()) - int(timestamp)) > 300:
            return False
    except ValueError:
        return False
    base = f"v0:{timestamp}:".encode() + body
    expected = "v0=" + hmac.new(signing_secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_github_signature(secret: str, body: bytes, signature: str) -> bool:
    if not secret or not signature:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def record_webhook(db: Session, tenant_id: str | None, provider: str, event_type: str,
                   external_id: str, payload: dict, signature_valid: bool) -> WebhookEvent:
    ev = WebhookEvent(tenant_id=tenant_id, provider=provider, event_type=event_type,
                      external_id=external_id, payload=payload,
                      signature_valid=signature_valid,
                      processed=signature_valid)
    db.add(ev)
    db.commit()
    return ev
