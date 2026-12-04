"""Inbound webhooks (Phase 4). No JWT here — the provider calls us, so
authentication is the HMAC signature. Bad signatures -> 401 and the event
is recorded as unprocessed, never acted on. Slack url_verification is
answered with the challenge. GitHub ping -> pong.
"""
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app import connectors as conn_mod
from app.config import settings
from app.database import get_db
from app.models import Workspace

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def _tenant_from_payload(db: Session, payload: dict):
    # Webhooks carry no tenant id; resolve via the team/org in the payload
    # only when a workspace has stored that mapping in its integration
    # config. Until then the event is stored tenant-less (audit only).
    return None


@router.post("/slack")
async def slack_webhook(request: Request, db: Session = Depends(get_db)):
    body = await request.body()
    sig = request.headers.get("X-Slack-Signature", "")
    ts = request.headers.get("X-Slack-Request-Timestamp", "")
    secret = settings.SLACK_SIGNING_SECRET or ""
    valid = conn_mod.verify_slack_signature(secret, ts, body, sig)
    try:
        payload = json.loads(body.decode() or "{}")
    except Exception:
        payload = {}
    if payload.get("type") == "url_verification" and valid:
        return {"challenge": payload.get("challenge")}
    if not valid:
        conn_mod.record_webhook(db, None, "slack", payload.get("type", "event"),
                                payload.get("event_id"), payload, False)
        raise HTTPException(status_code=401, detail="Invalid Slack signature")
    ev = conn_mod.record_webhook(db, None, "slack",
                                 (payload.get("event") or {}).get("type", "event"),
                                 payload.get("event_id"), payload, True)
    return {"ok": True, "event_id": ev.id}


@router.post("/github")
async def github_webhook(request: Request, db: Session = Depends(get_db)):
    body = await request.body()
    sig = request.headers.get("X-Hub-Signature-256", "")
    secret = settings.GITHUB_WEBHOOK_SECRET or ""
    valid = conn_mod.verify_github_signature(secret, body, sig)
    try:
        payload = json.loads(body.decode() or "{}")
    except Exception:
        payload = {}
    event_type = request.headers.get("X-GitHub-Event", "unknown")
    if not valid:
        conn_mod.record_webhook(db, None, "github", event_type,
                                str((payload.get("issue") or {}).get("id") or
                                    (payload.get("pull_request") or {}).get("id") or ""),
                                payload, False)
        raise HTTPException(status_code=401, detail="Invalid GitHub signature")
    if event_type == "ping":
        conn_mod.record_webhook(db, None, "github", "ping", "", payload, True)
        return {"msg": "pong"}
    ext_id = str((payload.get("issue") or {}).get("id") or
                 (payload.get("pull_request") or {}).get("id") or "")
    ev = conn_mod.record_webhook(db, None, "github", event_type, ext_id, payload, True)
    return {"ok": True, "event_id": ev.id}


@router.get("/oauth/{provider}/callback")
def oauth_callback(provider: str, code: str, state: str, db: Session = Depends(get_db)):
    """Canonical OAuth callback (the URL registered with each provider).
    The tenant comes from the HMAC-signed state, not from the URL, so a
    forged callback cannot hijack another workspace."""
    if provider not in conn_mod.CONNECTORS:
        raise HTTPException(status_code=404, detail="Unknown integration (planned only)")
    try:
        payload = conn_mod.verify_state(state)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    workspace_id = payload.get("workspace_id")
    if payload.get("provider") != provider or not workspace_id:
        raise HTTPException(status_code=400, detail="OAuth state does not match this provider/workspace")
    if not db.query(Workspace).filter(Workspace.id == workspace_id).first():
        raise HTTPException(status_code=404, detail="Workspace not found")
    oauth_client = conn_mod.get_oauth_client(db, workspace_id, provider) or conn_mod.env_oauth_client(provider)
    if not oauth_client:
        raise HTTPException(status_code=400, detail="No OAuth client configured")
    connector = conn_mod.get_connector(provider)
    try:
        token = connector.exchange_code(db, workspace_id, code, oauth_client)
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Token exchange failed: {exc}")
    if not token or not token.get("access_token"):
        raise HTTPException(status_code=401, detail="Token exchange returned no access token")
    try:
        conn_mod.store_token(db, workspace_id, provider, token, payload["user_id"])
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    try:
        with connector.http_client(token) as client:
            info = connector.verify(client, token)
    except Exception as exc:
        from app.models import Integration as _Int
        row = db.query(_Int).filter(_Int.tenant_id == workspace_id, _Int.provider == provider).first()
        if row:
            row.status = "error"
            cfg = dict(row.config or {}); cfg["last_error"] = str(exc)[:500]; row.config = cfg
            db.commit()
        raise HTTPException(status_code=401, detail=f"Token stored but verification failed: {exc}")
    from app.audit import audit as _audit
    from app.models import Integration as _Int
    row = db.query(_Int).filter(_Int.tenant_id == workspace_id, _Int.provider == provider).first()
    if not row:
        row = _Int(tenant_id=workspace_id, provider=provider, status="connected")
        db.add(row)
    else:
        row.status = "connected"
        cfg = dict(row.config or {}); cfg.pop("last_error", None); row.config = cfg
    db.commit()
    _audit(db, "integration.connected", tenant_id=workspace_id, user_id=payload["user_id"],
           detail={"provider": provider, "via": "oauth"})
    return {"provider": provider, "status": "connected", "verified": info}
