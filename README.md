# Company Brain — Autonomous Enterprise AI Operating System (Phase 7 — professional polish)

An AI operating system for businesses: upload company documents, and the
Company Brain indexes them, answers questions with citations, delegates
work to specialised agents through a secure tool broker, records decisions,
trains small tenant-specific adapters, and remembers everything — with
strict multi-tenant isolation.

Phase 2 adds the Intelligence Engine: real vector embeddings (MiniLM when
available, deterministic hashed TF-IDF otherwise) fused with FTS + TF-IDF
by reciprocal-rank fusion, a knowledge graph with neighbours + evidence,
a router evaluation harness, deeper persistent memory (temporal facts,
conflicts, conversation summaries, workflow memory), and an editable
company profile that Brain answers cite.

## Live deployment (free tiers)

- **Website:** https://company-brain-frontend.onrender.com
- **API:** https://company-brain-backend-w77j.onrender.com
  (`GET /health` → `{"status":"ok","service":"company-brain","version":"0.10.0"}`)
- **Repo:** https://github.com/ozrehan/company-brain

Live-verified 2026-12-05: register → workspace → upload → cited answer,
all against the public URLs (see DEPLOYMENT.md). Free-tier limits apply:
services sleep after ~15 min idle, the free Postgres expires 2027-01-03,
and uploaded files live on ephemeral disk (see DEPLOYMENT.md).

## Quick start (local dev, SQLite — no keys needed)

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp ../.env.example .env   # optional; defaults work out of the box
.venv/bin/uvicorn app.main:app --reload --port 8000
# Frontend (separate terminal):
cd ../frontend && npm install && npm run build && npm run dev
# App: http://localhost:3000  ·  API: http://localhost:8000  ·  Docs: http://localhost:8000/docs
```

Default model provider: a **local extractive answerer** (TF-IDF retrieval +
extractive summarisation with citations). No LLM API key is required.
OpenAI-compatible, Ollama and AWS Bedrock (Nova) providers activate only
when their env keys are set.

Phase 6 completes Advanced Autonomy: all 15/15 agents implemented,
cross-department workflow templates (retention, product launch, quarterly
review) that run one child task per department with a single verified
outcome, proactive monitors (retention / document-change / integration-health
/ cost) that create real alert tasks, KPIs computed from the tenant's own
CSVs and memos, a governed autonomy policy (low-risk auto vs approval is
enforced and testable), a continuous-evaluation loop that records router
evals and recommendations (never auto-applied), and a second-agent
challenge that flags claims without citations.

## Run the tests

```bash
cd backend && .venv/bin/python -m pytest -q ../tests
.venv/bin/python ../scripts/e2e_acceptance.py   # 60-step acceptance flow (Phases 1–6, final)
.venv/bin/python ../scripts/eval_router.py      # router eval harness (5 tasks)
.venv/bin/python ../scripts/eval_training.py    # training eval (adapter F1 + Brain adapter label)
```

## Production (PostgreSQL + Docker)

```bash
cp .env.example .env   # set JWT_SECRET, VAULT_KEY, DATABASE_URL
docker compose up --build
# Apply the Postgres schema:
psql "$DATABASE_URL" -f backend/migrations/001_init_postgres.sql
```

See [DEPLOYMENT.md](DEPLOYMENT.md), [ARCHITECTURE.md](ARCHITECTURE.md),
[SECURITY.md](SECURITY.md), [API.md](API.md) and
[IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) (honest per-deliverable status).

## What Phase 1 does

- Auth (bcrypt + JWT), workspaces as tenants, RBAC (owner/admin/member/viewer)
- Document upload with validation, magic-byte checks, extraction
  (.txt/.md/.csv/.pdf/.docx/.xlsx), chunking, SHA-256 dedup, PII flagging
- Hybrid retrieval (SQLite FTS5 + TF-IDF cosine) with citations
- Company Brain chat with a model router (local / OpenAI / Ollama / Bedrock)
  and a registered catalog of all model families (Ergo, Nova, Qwen,
  DeepSeek, Mistral, Gemma, Llama, gpt-oss, Nemotron)
- Agent orchestration (15 agents registered; 4 implemented in Phase 1),
  tool broker with approval gates, prompt-injection defence
- Training Centre (Phase 5, full): dataset governance (quality reports, schema detection, PII redaction, retention), local adapter jobs with F1/per-label/RAG eval, run tracking, deploy approval gate, A/B tests, drift alerts, cloud fine-tune definitions (Bedrock/OpenAI/Gemini) + HF LoRA (GPU-only)
  with evaluation, deploy/rollback, export, deletion, consent flags
- Decision Engine: options, evidence, maker, confidence, risk, outcome;
  high-risk always needs a human; autonomy policy editable in Settings
- Persistent memory (facts, conversations, decisions, workflow outcomes,
  entities/relationships) in the DB with provenance — survives restarts
- Credential vault (Fernet-encrypted at rest), audit log, integrations
  registry for 15 systems (honest disconnected status)

## What Phase 2 does

- Hybrid retrieval, real: vector embeddings + FTS5 + TF-IDF fused by
  reciprocal-rank fusion, per-signal scores on every citation, a 0.05
  relevance floor, and incremental re-indexing (hash check — only
  changed/new chunks are re-embedded). Embedding backend is reported
  honestly: MiniLM (`all-MiniLM-L6-v2`, 384-d) when loadable, otherwise a
  deterministic hashed TF-IDF embedding (1024-d, stemmed, IDF-weighted).
- Knowledge graph: people, departments, products, money, dates and
  policies extracted with relations (leads, works_on, mentions), neighbours
  + evidence via API, graph expansion of retrieval context.
- Model router, stronger: persisted decisions, a 5-task evaluation harness
  (`scripts/eval_router.py`, accuracy/latency/cost in DB), fallback chain
  actually exercised, Ergo preferred for code/complex analysis when
  Bedrock is configured, per-family context limits in the catalog.
- Persistent memory, deeper: temporal facts (`valid_from`/`valid_to`,
  supersede without rewriting history), conflict detection (contradictory
  numbers in different documents are both surfaced), conversation
  summarisation, decision outcomes, workflow memory consulted before
  planning.
- Company profile: editable in Settings; Brain answers cite it when the
  question overlaps it.

## What Phase 3 does

- **Background workers, real:** a persistent Job table + in-process worker thread (queued → running → done/failed, retries with exponential backoff, cancellation, idempotent enqueue, dead-letter queue). Celery + Redis are wired as the production path (`app/celery_app.py`, `celery_worker` service in docker-compose) and APScheduler enqueues scheduled checks — but no Redis server exists on this VM, so Celery is not the tested path here.
- **Approved actions actually execute:** approving a high-risk action now runs the safe subset and verifies the artefact — `send_email` writes a real `.eml` to the tenant outbox (SMTP only if SMTP_* is configured, otherwise honestly labelled outbox-only), `create_document` / `update_company_profile` / `export_data` write real artefacts, `delete_document` needs a second confirmation and is soft-delete only. `transfer_money` and `change_permissions` are never executed. Re-approving returns 400 and executes once.
- **10 of 15 agents implemented:** Finance (real CSV totals + anomalies), HR (handbook policy answers), Sales (pipeline + top customers), Marketing (campaign outline from product docs), Customer Support (ticket triage + high-priority reply drafts), Project Management (milestones + blockers) join the Phase 1 four.
- **Orchestrator hardened:** a LangGraph state machine (plan → execute → verify → escalate → finish) with per-step timeline + checkpoints, parallel execution of independent steps, resume-from-checkpoint after a crash, conflict detection (second writer to the same entity is blocked), and distinct states — completed / partially_completed / failed / awaiting_approval / blocked_by_permissions / needs_info. Permanent failure lands in the DLQ, never fake success.
- **Reliability:** failure-injection hook (tests only) proves retry-then-succeed and permanent-failure → DLQ; metrics now include jobs, DLQ count, avg step latency, retry rate and verified executions.

## What Phase 4 does

- **Connector framework, real:** one `Connector` base class — vault-only
  credentials, scopes, OAuth with HMAC-signed state, verify-before-connected,
  incremental sync via cursor, tenacity retry on 429/5xx, sync logs, webhook
  HMAC verification. New connectors follow `backend/CONNECTOR_TEMPLATE.md`
  (subclass + one registry line).
- **Four working integrations:** Google Workspace (Gmail + Drive),
  Microsoft 365 (Outlook + OneDrive via Graph), Slack (channels/history/post)
  and GitHub (repos/issues/PRs) — real OAuth flows (google-auth-oauthlib,
  msal) and real REST parsing. Synced items are ingested as real tenant
  documents and are searchable via hybrid retrieval; the second sync fetches
  only new items. Sync without credentials → 401, never fake success.
- **Approval-gated external posts:** `slack_post_message` and
  `github_create_issue` are high-risk tools — approving one executes it for
  real via the connector (verified ExecutionRecord); without a token the
  execution fails, never claimed as posted.
- **Webhooks:** Slack (`v0` signature, `url_verification` challenge) and
  GitHub (HMAC-SHA256, `ping` → pong); bad signatures → 401 and the event
  is recorded as unprocessed.
- **Scheduled sync:** APScheduler enqueues an hourly incremental sync job
  for every connected integration; sync also enqueues a persistent worker
  job by default (`?mode=sync` runs inline).

## What Phase 4 does NOT do (see IMPLEMENTATION_STATUS.md)

Full fine-tuning of large models, live third-party sync against the live
services (no OAuth credentials exist on this VM — sync was tested against
stub servers returning real provider JSON, not against Google/Microsoft/
Slack/GitHub themselves), SSO/MFA, RLS
enforcement in Postgres (schema provided, enablement is a manual step).
Embeddings here are the hashed TF-IDF fallback, not MiniLM — MiniLM was
attempted (see requirements.txt) but torch did not finish installing on
this VM; the code switches to MiniLM automatically when it is installed,
and stored vectors are re-indexed on backend change.
