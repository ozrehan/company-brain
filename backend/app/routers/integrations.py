"""Integrations API (Phase 4).

Status is honest at every step: disconnected / not_configured / connected
(only after a real auth + a real verify API call) / error. Sync enqueues a
persistent worker job by default (202 + job id); ``?mode=sync`` runs it
inline (small syncs / tests). Sync without credentials -> 401, never a
fake success. OAuth credentials are stored encrypted in the vault only.
"""
import json
import os
import secrets

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import connectors as conn_mod
from app import integrations, security, vault as vault_mod, worker
from app.audit import audit
from app.database import get_db
from app.models import Credential, Integration, IntegrationSyncLog, User
from app.schemas import IntegrationConnectIn

router = APIRouter(prefix="/workspaces/{workspace_id}/integrations", tags=["integrations"])


def _row(db, workspace_id, provider):
    row = db.query(Integration).filter(
        Integration.tenant_id == workspace_id, Integration.provider == provider).first()
    if not row:
        row = Integration(tenant_id=workspace_id, provider=provider, status="disconnected")
        db.add(row)
        db.commit()
    return row


def _detail(row: Integration) -> dict:
    cfg = row.config or {}
    total_new = 0
    return {"provider": row.provider,
            "name": integrations.CONNECTORS.get(row.provider, {}).get("name", row.provider),
            "scopes": integrations.CONNECTORS.get(row.provider, {}).get("scopes", []),
            "status": row.status,
            "last_sync_at": row.last_sync_at.isoformat() if row.last_sync_at else None,
            "items_synced": cfg.get("items_synced_total", 0),
            "last_error": cfg.get("last_error"),
            "sync_cursor": cfg.get("sync_cursor"),
            "has_token": _has_token_cached(row)}


def _has_token_cached(row: Integration) -> bool:
    # Cheap check via the DB session is done by callers that need it; the
    # list endpoint reports token presence from a separate query below.
    return False


@router.get("")
def list_integrations(workspace_id: str, user: User = Depends(security.get_current_user),
                      db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    out = []
    for provider, meta in integrations.CONNECTORS.items():
        row = _row(db, workspace_id, provider)
        token = conn_mod.get_token(db, workspace_id, provider) if provider in conn_mod.CONNECTORS else None
        d = _detail(row)
        d["has_token"] = bool(token)
        # A row that claims connected but has no token is lying: correct it.
        if row.status == "connected" and not token:
            row.status = "disconnected"
            db.commit()
            d["status"] = "disconnected"
        out.append(d)
    return out


@router.get("/{provider}")
def get_integration(workspace_id: str, provider: str,
                    user: User = Depends(security.get_current_user),
                    db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    if provider not in integrations.CONNECTORS:
        raise HTTPException(status_code=404, detail="Unknown integration")
    row = _row(db, workspace_id, provider)
    d = _detail(row)
    d["has_token"] = bool(conn_mod.get_token(db, workspace_id, provider)) if provider in conn_mod.CONNECTORS else False
    return d


@router.post("/connect", status_code=201)
def connect(workspace_id: str, data: IntegrationConnectIn,
            user: User = Depends(security.get_current_user),
            db: Session = Depends(get_db)):
    """Store OAuth client credentials (encrypted, vault only) and report
    that OAuth must still be completed. Never claims 'connected' here."""
    security.require_membership(workspace_id, user, db, min_role="admin")
    if data.provider not in integrations.CONNECTORS:
        raise HTTPException(status_code=404, detail="Unknown integration")
    if not data.client_id or not data.client_secret:
        status, detail = "not_configured", (
            "No credentials supplied. Provide client_id + client_secret (stored "
            "encrypted in the vault), then complete the OAuth flow; the integration "
            "is reported as not_configured, not connected.")
    else:
        try:
            conn_mod.store_oauth_client(db, workspace_id, data.provider,
                                        data.client_id, data.client_secret, user.id)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
        status, detail = "disconnected", (
            "OAuth client stored encrypted. Complete the OAuth flow "
            f"GET /workspaces/{workspace_id}/integrations/{data.provider}/oauth/start "
            "to connect — no connection exists yet.")
    row = _row(db, workspace_id, data.provider)
    row.status = status
    db.commit()
    audit(db, "integration.connect_attempt", tenant_id=workspace_id, user_id=user.id,
          detail={"provider": data.provider, "status": status})
    return {"provider": data.provider, "status": status, "detail": detail}


@router.post("/{provider}/token", status_code=201)
def store_token_endpoint(workspace_id: str, provider: str, data: dict,
                         user: User = Depends(security.get_current_user),
                         db: Session = Depends(get_db)):
    """Store an already-obtained access token (bot/API-token providers,
    or a token obtained out-of-band). Encrypted in the vault; verified
    with a real API call before the status becomes connected."""
    security.require_membership(workspace_id, user, db, min_role="admin")
    if provider not in conn_mod.CONNECTORS:
        raise HTTPException(status_code=404, detail="Unknown integration (planned only)")
    token = data.get("access_token")
    if not token:
        raise HTTPException(status_code=400, detail="access_token is required")
    try:
        conn_mod.store_token(db, workspace_id, provider,
                             {"access_token": token, "refresh_token": data.get("refresh_token")},
                             user.id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    # Verify with a real API call before claiming connected.
    connector = conn_mod.get_connector(provider)
    try:
        with connector.http_client({"access_token": token}) as client:
            info = connector.verify(client, {"access_token": token})
    except Exception as exc:
        row = _row(db, workspace_id, provider)
        row.status = "error"
        cfg = dict(row.config or {}); cfg["last_error"] = str(exc)[:500]; row.config = cfg
        db.commit()
        raise HTTPException(status_code=401, detail=f"Token verification failed: {exc}")
    row = _row(db, workspace_id, provider)
    row.status = "connected"
    cfg = dict(row.config or {}); cfg.pop("last_error", None); row.config = cfg
    db.commit()
    audit(db, "integration.connected", tenant_id=workspace_id, user_id=user.id,
          detail={"provider": provider, "verified_as": str(info)[:200]})
    return {"provider": provider, "status": "connected", "verified": info}


@router.get("/{provider}/oauth/start")
def oauth_start(workspace_id: str, provider: str,
                user: User = Depends(security.get_current_user),
                db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    if provider not in conn_mod.CONNECTORS:
        raise HTTPException(status_code=404, detail="Unknown integration (planned only)")
    oauth_client = conn_mod.get_oauth_client(db, workspace_id, provider) or conn_mod.env_oauth_client(provider)
    if not oauth_client:
        raise HTTPException(status_code=400, detail=(
            f"No OAuth client configured for {provider}. Store client_id/client_secret "
            "via POST /integrations/connect or set them in the environment first."))
    state = conn_mod.sign_state({"workspace_id": workspace_id, "user_id": user.id,
                                 "provider": provider, "nonce": secrets.token_urlsafe(16)})
    url = conn_mod.get_connector(provider).authorization_url(state, oauth_client)
    return {"provider": provider, "authorization_url": url, "state": state,
            "note": "Open the authorization_url in a browser, approve, and the provider "
                    "will redirect back to the callback with a code."}


# NOTE: the canonical OAuth callback is GET /api/v1/webhooks/oauth/{provider}/callback
# (routers/webhooks.py) — the tenant comes from the HMAC-signed state, so
# the provider redirect URL does not need a workspace_id in the path.
# See connectors.redirect_uri().


@router.post("/{provider}/sync")
def sync(workspace_id: str, provider: str, mode: str = Query("async"),
         user: User = Depends(security.get_current_user),
         db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    if provider not in integrations.CONNECTORS:
        raise HTTPException(status_code=404, detail="Unknown integration")
    if provider not in conn_mod.CONNECTORS:
        raise HTTPException(status_code=501, detail=f"Sync for {provider} is planned only — no working connector yet")
    if not conn_mod.get_token(db, workspace_id, provider):
        raise HTTPException(status_code=401, detail=(
            f"No credentials for {provider}. Complete OAuth or store a token first; "
            "sync is not_configured, not faked."))
    if mode == "sync":
        try:
            result = conn_mod.sync_integration(db, workspace_id, user.id, provider)
        except conn_mod.NotConfiguredError as exc:
            raise HTTPException(status_code=401, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Sync failed: {exc}")
        return result
    job = worker.enqueue_job(db, workspace_id, "integration_sync", {"provider": provider},
                             user_id=user.id,
                             idempotency_key=f"sync-{workspace_id}-{provider}-manual")
    worker.ensure_worker_started()
    return {"provider": provider, "status": "queued", "job_id": job.id,
            "note": "Sync enqueued as a background job; poll GET /jobs/{job_id}."}


@router.get("/{provider}/sync-logs")
def sync_logs(workspace_id: str, provider: str,
              user: User = Depends(security.get_current_user),
              db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    rows = (db.query(IntegrationSyncLog).filter(
        IntegrationSyncLog.tenant_id == workspace_id,
        IntegrationSyncLog.provider == provider)
        .order_by(IntegrationSyncLog.finished_at.desc()).limit(50).all())
    return [{"id": r.id, "status": r.status, "items_synced": r.items_synced,
             "items_new": r.items_new, "cursor": r.cursor, "error": r.error,
             "started_at": r.started_at.isoformat() if r.started_at else None,
             "finished_at": r.finished_at.isoformat() if r.finished_at else None}
            for r in rows]


@router.post("/{provider}/disconnect")
def disconnect(workspace_id: str, provider: str,
               user: User = Depends(security.get_current_user),
               db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db, min_role="admin")
    if provider not in integrations.CONNECTORS:
        raise HTTPException(status_code=404, detail="Unknown integration")
    if provider not in conn_mod.CONNECTORS:
        row = _row(db, workspace_id, provider)
        row.status = "disconnected"
        db.commit()
        return {"provider": provider, "status": "disconnected", "credentials_revoked": 0}
    return conn_mod.disconnect_integration(db, workspace_id, user.id, provider)
