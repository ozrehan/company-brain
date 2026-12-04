# Deployment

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
