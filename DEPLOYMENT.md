# Deployment

## Live deployment (free tiers, verified 2026-12-05)

- **Frontend (public website):** https://company-brain-frontend.onrender.com
- **Backend API:** https://company-brain-backend-w77j.onrender.com
  (`GET /health` → `{"status":"ok","service":"company-brain","version":"0.10.0"}`)
- **GitHub repo:** https://github.com/ozrehan/company-brain (public)
- **Database:** Render free PostgreSQL `company-brain-db`
  (Postgres 16, Singapore region, internal `DATABASE_URL` with the
  `postgresql+psycopg://` scheme). No SQLite fallback is used in production.
- **Secrets:** `JWT_SECRET` (random) and `VAULT_KEY` (Fernet) are set as
  Render environment variables only — they are not in the repo, chat, or
  any file on disk.

Live verification (2026-12-05, against the public URLs): register → 201,
workspace create → 201, upload of `docs/sample_docs/acme_q3_retention_memo.txt`
→ 201 (`status: indexed`, 2 chunks), ask "Why did customer retention drop
in Q3?" → 200 with a cited answer from the memo (2 citations).
Frontend served HTTP 200 and its built bundle contains the public backend
URL; backend CORS allows the frontend origin; `/readiness` → `database: ok`.

### How it was deployed (all free, no card, no paid trial)

1. Pushed the repo to GitHub (`ozrehan/company-brain`, public).
2. Render: free PostgreSQL `company-brain-db` + free Python web service
   `company-brain-backend` from the repo (build `pip install -r
   backend/requirements.txt`, start `cd backend && uvicorn app.main:app
   --host 0.0.0.0 --port $PORT`, health check `/health`).
3. Render: free Node web service `company-brain-frontend` from the same
   repo (`rootDir: frontend`, build `npm install && npm run build`,
   start `npm start`), env `NEXT_PUBLIC_API_URL` = public backend URL
   (inlined at build time — changing it needs a redeploy).
4. Backend env: `DATABASE_URL` (Render Postgres, internal), `JWT_SECRET`,
   `VAULT_KEY`, `PYTHON_VERSION=3.12.0`, `CORS_ORIGINS` =
   `http://localhost:3000,https://company-brain-frontend.onrender.com`.

Note: `render.yaml` in the repo is a reference Blueprint only — the live
services were created via the Render API, not from the Blueprint, so the
Blueprint would create duplicates if applied.

### Vercel (not used — connection pending)

The frontend was planned for Vercel, but the Vercel connector is
**not connected** in this workspace (`vercel status` → `not_connected`),
and connecting it needs the user to open the Vercel authorisation page.
Until then the frontend runs on Render (free) as above. To move it to
Vercel later: connect Vercel, import `ozrehan/company-brain` with root
directory `frontend`, framework Next.js, env
`NEXT_PUBLIC_API_URL=https://company-brain-backend-w77j.onrender.com`,
deploy on the free tier, then update backend `CORS_ORIGINS` to add the
Vercel URL.

## Honest limits of this free deployment

- **Free web services sleep after ~15 minutes of inactivity.** The first
  request after a sleep takes ~30–60 s to wake the service; this is
  normal on the free tier, not an outage.
- **Free PostgreSQL expires 2027-01-03** (Render free-DB policy, 30 days
  from creation). Before then, export the data or upgrade the database —
  after expiry the database is deleted.
- **Uploads / outbox / exports live on the service's ephemeral disk.**
  Files uploaded to the backend do NOT survive a redeploy or a service
  restart (no persistent disk is attached on the free tier). Database
  rows (documents, chunks, tasks, memory) persist in Postgres; the
  uploaded files themselves do not. For production, attach a Render
  persistent disk or move uploads to object storage.
- **No provider keys are configured** (OpenAI / Claude / Gemini / Bedrock):
  the live app runs on the local extractive provider only. Add keys as
  Render env vars to enable the other providers.
- **No SSO/MFA** (see IMPLEMENTATION_STATUS.md).

## Local development (SQLite)

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
cd ../frontend && npm install && npm run dev   # http://localhost:3000
```

## Production (Docker + PostgreSQL)

```bash
cp .env.example .env
# Set JWT_SECRET (long random), VAULT_KEY (Fernet key), and any provider keys.
docker compose up --build
psql "$DATABASE_URL" -f backend/migrations/001_init_postgres.sql
```

Services: `db` (pgvector/pg16), `backend` (FastAPI :8000), `frontend`
(Next.js :3000). Uploads persist in the `uploads` volume; Postgres data in
`pgdata`.

## Production checklist

1. Set `JWT_SECRET` and `VAULT_KEY` to strong random values.
2. Apply `001_init_postgres.sql`; enable RLS policies (see comments in the file).
3. Put the services behind TLS (reverse proxy) and restrict CORS_ORIGINS.
4. Configure backups for Postgres and the uploads volume.
5. Set provider keys only if you intend to use them; the local provider
   works without any.
6. Never run with the dev `JWT_SECRET` default.

## Health / readiness

- `GET /health` — liveness.
- `GET /readiness` — database connectivity (503 when the DB is down).
