# Connector template — add a new integration without rewriting core code

1. Subclass `app.connectors.Connector` in `app/connectors.py`:
   - set `provider` (slug, must also exist in `app/integrations.py` CONNECTORS
     with its name + scopes), `name`, `scopes`, `auth_kind`.
   - `authorization_url(state, oauth_client)` — build the provider's OAuth
     URL (use the provider's OSS SDK where it owns the flow, e.g.
     google-auth-oauthlib / msal; a plain URL is fine for simple OAuth2).
   - `exchange_code(db, tenant_id, code, oauth_client, http_client=None)` —
     exchange the code for a token dict `{"access_token": ...}`. If a test
     transport is set (`connectors.get_test_transport(provider)`), exchange
     over httpx so tests stay deterministic.
   - `verify(client, token)` — one cheap real API call proving the token
     works (e.g. `/me`, `auth.test`, `/user`). Must raise on a bad token.
   - `fetch_items(client, token, cursor)` — return `list[SyncedItem]` using
     the existing `_get`/`_post` helpers (tenacity retry on 429/5xx).
     Only items newer than `cursor` (an ISO timestamp) should be returned;
     the sync engine dedupes by SHA-256 and stores the new max cursor.
   - Optionally `post_message` / `create_issue` for approval-gated writes.
2. Register one line: `CONNECTORS["slug"] = YourConnector()` in
   `app/connectors.py`, and add the provider to the `env_oauth_client`
   mapping if it uses OAuth client id/secret from the environment.
3. Add the OAuth client id/secret to `.env.example` and `API.md`.
4. Add a test in `tests/test_integrations_phase4.py` (or a new file):
   build an `httpx.MockTransport` stub returning the provider's real JSON
   shapes, set it with `connectors.set_test_transport`, store a token via
   `POST /admin/vault` or `connectors.store_token`, then assert the sync
   ingests items, is searchable, and the second sync fetches only new items.
   Also assert sync-without-credentials -> 401 and a bad webhook
   signature -> 401 where the provider supports webhooks.
5. Add the provider to the ARCHITECTURE.md OSS licence table if a new
   SDK is used, and to IMPLEMENTATION_STATUS.md (§9) honestly.

Rules that apply to every connector:
- Credentials go ONLY in the Fernet vault (`Credential` table, encrypted
  JSON). Never in logs, never in `Integration.config`, never in a prompt.
- Status is `connected` only after verify() succeeds. No credentials ->
  `NotConfiguredError` (API 401), never a fake sync.
- All synced items are tenant-scoped; every query filters by tenant_id.
- Webhook handlers must verify the HMAC signature before processing.
