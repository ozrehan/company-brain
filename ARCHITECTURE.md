# Architecture

## Decisions and reasoning

| Decision | Reasoning |
|---|---|
| **SQLite for dev/test, PostgreSQL for prod** | No Postgres/Docker binaries exist on the dev VM, so the code must run and pass tests here. SQLAlchemy 2.x with a dialect-agnostic schema makes the same code run on both. Postgres DDL (incl. pgvector + RLS comments) ships in `backend/migrations/001_init_postgres.sql`; `docker-compose.yml` runs Postgres (pgvector image) in prod. |
| **TF-IDF + FTS5 retrieval now; embeddings later** | The default provider must work with zero API keys. TF-IDF + SQLite FTS5 is real, testable retrieval with citations. The Postgres schema already has an `embedding vector(1536)` column and a GIN full-text index, so Phase 2 can add embeddings without a schema redesign. |
| **Embeddings (Phase 2): MiniLM preferred, hashed TF-IDF fallback** | `sentence-transformers` + `all-MiniLM-L6-v2` (384-d) is the intended backend, but it pulls torch (~2 GB) and this VM's /tmp is a 512 MB tmpfs, so the install failed once on ENOSPC and stalled on the torch download the second time. The fallback is a deterministic hashed TF-IDF embedding (1024-d, stemmed tokens, corpus IDF, bigrams, unit-normalised, 0.05 relevance floor). It is weaker than MiniLM — unrelated queries can still score ~0.03 by hash collision, hence the floor — but it is real, reproducible and testable, and the active backend is reported in the catalog. Stored vectors carry model_name/dim/text_hash, so switching backends re-indexes automatically. Postgres prod uses pgvector `vector(384)` (migrations/002); SQLite dev stores JSON. |
| **Local extractive provider as default** | Guarantees the product runs offline, keeps sensitive data in-tenant, and costs nothing. Stronger providers are a router choice, not a dependency. |
| **FastAPI + SQLAlchemy + Next.js 14** | Type-safe, well-understood, easy to hire for; FastAPI's dependency injection carries the tenant context; Next.js App Router gives a premium SSR shell with a small client bundle. |
| **Synchronous orchestrator in Phase 1** | Tasks run inline so the acceptance flow is deterministic and testable. State is persisted after every step, so Phase 3 can move execution to background workers (Celery/RQ + Redis) without changing the task model. |
| **Use mature OSS as dependencies, don't reinvent (Phase 3 direction)** | LangGraph (state-machine orchestration), Celery + Redis (prod workers), APScheduler (scheduled checks) are used via pip as normal dependencies, never vendored or claimed as our code; licences are listed below. Each was tried in the venv first — all three installed cleanly here. Where a library cannot run here (no Redis server on this VM), the in-house path that actually runs is kept and the OSS path is documented as prod-only, never faked as tested. |
| **LangGraph state machine (Phase 3)** | The orchestrator is a compiled `StateGraph`: plan → execute → verify → escalate → finish, with a small serialisable state (task id, step index, outcome). All durable state stays in the DB, so the graph is restart-safe. A plain sequential fallback runs only if LangGraph import/invoke raises, and that fallback is audit-logged. |
| **In-process worker first, Celery in prod (Phase 3)** | The Job table is the single source of truth for both paths. The in-process thread is what runs and is tested here (no Redis needed); the Celery task calls the same `run_job_once` handler. APScheduler only enqueues jobs, never executes work, so a missed tick is a queued job, not lost work. |
| **Connector framework (Phase 4)** | One `Connector` base class (`app/connectors.py`): vault-only auth, scopes, OAuth start/callback with HMAC-signed state, verify-before-connected, incremental sync via cursor, tenacity retry on 429/5xx, sync logs, webhook HMAC verification. New connectors follow `backend/CONNECTOR_TEMPLATE.md` — subclass + one registry line, no core rewrite. |
| **Live integrations (Phase 4)** | Google Workspace (Gmail + Drive), Microsoft 365 (Outlook + OneDrive via Graph), Slack (channels/history/post), GitHub (repos/issues/PRs) — real httpx REST parsing + the OSS SDKs where they own the flow (google-auth-oauthlib OAuth, msal token exchange, slack-sdk verify/post, PyGithub verify). Live services NOT tested here (no credentials on this VM); tests run the same parsing/dedup/cursor/retry code against `httpx.MockTransport` stubs. Sync without credentials → 401, never fake success. |
| **Approved-action execution (Phase 3)** | Execution is a separate module (`executor.py`) from the approval decision. One ExecutionRecord per approval_id (unique) makes re-approval idempotent; every execution is verified (artefact exists / row updated) before it is reported as executed. Email without SMTP goes to a tenant outbox and is labelled outbox-only — never "sent". Phase 4 adds approval-gated `slack_post_message` / `github_create_issue`, executed for real via the connector. |
| **Tool broker between model and side effects** | The model never executes anything. The broker validates tool names, argument schemas, permissions and policy, and high-risk tools always require approval. This is the single most important security boundary. |
| **Tenant = workspace; tenant_id on every row** | Every query filters by `tenant_id` derived from JWT membership, never from the client. Postgres RLS policies are provided as defence-in-depth (manual enablement step, documented). |
| **Small local adapter, not LLM fine-tuning** | A TF-IDF + logistic-regression classifier on tenant-labelled examples is a real, trainable, evaluable, deployable tenant-specific model. Claiming to fine-tune a trillion-parameter model locally would be false; cloud fine-tuning is a separate, honestly-gated job type. |

## Component map

```
frontend (Next.js 14, Tailwind, black/white/neutral)
  └─ lib/api.ts ──► backend (FastAPI)
backend/app
  ├─ main.py        app, CORS, logging, /health, /readiness
  ├─ config.py      env settings (no hardcoded secrets)
  ├─ database.py    SQLAlchemy engine (SQLite dev / Postgres prod), FTS5
  ├─ models.py      all tables; every tenant row carries tenant_id
  ├─ security.py    bcrypt, JWT, RBAC, membership enforcement
  ├─ ingestion.py   validation, extraction, chunking, PII, dedup
  ├─ retrieval.py   FTS5 + TF-IDF + vector hybrid search (RRF fusion)
  ├─ embeddings.py   MiniLM (when loadable) or hashed-TF-IDF vectors + incremental index
  ├─ company_context.py company profile + compact context block for Brain Q&A
  ├─ providers.py   provider ABC + local/OpenAI/Ollama/Bedrock + catalog
  ├─ router.py      model router + fallback chain + decision log + eval harness
  ├─ agents.py      15-agent registry (10 implemented in Phase 3)
  ├─ agent_handlers.py real per-agent analysis (CSV aggregates, handbook, triage)
  ├─ orchestrator.py LangGraph state machine: plan → execute → verify → escalate → finish
  ├─ connectors.py  Phase 4: Connector base class + Google/MS365/Slack/GitHub,
  │                   OAuth (HMAC-signed state), incremental sync, webhooks
  ├─ worker.py      in-process background worker (persistent Job table)
  │                   Phase 4: "integration_sync" job kind
  ├─ scheduler.py   APScheduler: enqueues scheduled checks + hourly
  │                   integration syncs as jobs
  ├─ executor.py    executes APPROVED actions + verifies artefacts
  │                   Phase 4: slack_post_message / github_create_issue
  ├─ celery_app.py  Celery prod worker (same job handler; needs Redis)
  ├─ tools.py       allowlisted tool broker + injection scan + failure-injection hook (tests)
  ├─ approvals.py   approval workflow
  ├─ decisions.py   Decision Engine + autonomy policy
  ├─ memory.py      persistent facts, entities, relationships (KG)
  ├─ training.py    dataset versioning, adapter jobs, eval, deploy/rollback
  ├─ vault.py       Fernet-encrypted credential store
  ├─ eval.py        metrics from persisted data
  └─ routers/       auth, workspaces, documents, brain, tasks, agents,
                    integrations, models, admin, training, decisions, memory,
                    webhooks (Phase 4: Slack/GitHub + OAuth callback)
```

## OSS dependencies used (Phases 3–4) — licences

| Library | Licence | Used for | Runs here? |
|---|---|---|---|
| LangGraph | MIT | Orchestration state machine (`app/orchestrator.py`) | Yes — installed, graph compiled, exercised by every task test |
| Celery | BSD-3-Clause | Production background worker (`app/celery_app.py`) | Wired only — no Redis server on this VM, so the Celery worker cannot connect here; the in-process worker is the tested path |
| Redis (client) | BSD-3-Clause | Celery broker/backend, prod only | Client installed; no server here |
| APScheduler | MIT | Scheduled checks enqueue jobs (`app/scheduler.py`) | Yes — installed; scheduler is started lazily, never auto-started in tests |
| google-api-python-client | Apache-2.0 | Google OAuth flow + Gmail/Drive API shapes (`app/connectors.py`) | Yes — installed; OAuth flow exercised in tests (authorization URL); live Google calls not tested (no credentials) |
| google-auth-oauthlib | Apache-2.0 | Google OAuth `Flow` (authorization URL + token exchange) | Yes — installed; used in `authorization_url`/`exchange_code` |
| msal | MIT | Microsoft 365 token exchange + authorization URL | Yes — installed; used in `authorization_url`/`exchange_code` (deprecation warning only: `get_authorization_request_url` suggests `initiate_auth_code_flow`) |
| slack-sdk | Apache-2.0 | Slack `WebClient` verify + postMessage | Yes — installed; used when no test transport is set |
| PyGithub | LGPL-3.0 | GitHub `Github.get_user` verify | Yes — installed; used when no test transport is set |
| tenacity | Apache-2.0 | Retry with exponential backoff on 429/5xx in connectors | Yes — installed; exercised by the rate-limit test (429 twice, then success) |
| datasets (HF) | Apache-2.0 | Arrow-backed eval datasets in the Training Centre (`app/training.py` `as_hf_dataset`) | Yes — installed 2026-12-05 (datasets 5.2.0 + pyarrow/pandas); used by every adapter job (log line `hf_dataset`) |
| scikit-learn | BSD-3-Clause | Local adapter (TF-IDF + logistic regression), F1/per-label metrics | Yes — installed; the real local training path |

## Best-of-best rule (Phase 5, user direction)

Open-source first where it is genuinely best — but if a closed/paid tool
is clearly better for a job, use it as an **optional** provider/integration
behind the router, never hard-required, never needed to run the core:

| Provider | Terms | Used for | Runs here? |
|---|---|---|---|
| Anthropic Claude (`ANTHROPIC_API_KEY`) | Proprietary, paid API (Anthropic terms) | Router's #2 choice for code / complex analysis when configured | No — no key on this VM; `NotConfigured`, never faked |
| Google Gemini (`GOOGLE_API_KEY` / `GEMINI_API_KEY`) | Proprietary, paid API (Google terms) | Router's #3 choice for long-context analysis; Gemini fine-tuning API for cloud jobs | No — no key on this VM; `NotConfigured`, never faked |
| Amazon Ergo / Nova via Bedrock | AWS Bedrock pricing/terms | Router's #1 choice for code / long-horizon work when configured | No — no AWS creds on this VM |
| OpenAI-compatible API | Provider's own terms | General hosted fallback | No — no key on this VM |

The router's hard-task order is Ergo → Claude → Gemini → OpenAI →
Ollama → local, picking the first *configured* one; sensitive data is
always local-only. The eval harness records `best_available` (configured
providers ranked best-first) in every run, so a comparison is against
the best provider that was actually available — no public-benchmark
claims, no invented scores, and no claim a paid model was used without
a key. Training cloud jobs: Bedrock / OpenAI / Gemini fine-tune APIs
are defined with a USD cost estimate and fail honestly without
credentials; Anthropic has no general fine-tuning API and fails honestly
on that ground. HF LoRA (transformers + peft) was attempted 2026-12-05:
pip `--dry-run` resolved transformers 5.26.0 / peft 0.22.0 / torch
2.15.0 + ~30 CUDA packages (several GB); not installed here, no GPU —
marked requires-GPU/infra, never faked as a training run.

None of these are vendored or claimed as our code. If any of them fails to install or breaks tests in a future phase, the fallback is the existing in-house implementation, noted honestly in IMPLEMENTATION_STATUS.md.

## Data flow (ask)

`question → membership check → hybrid retrieval: vector + FTS + TF-IDF
(RRF) + graph expansion → company-context block (profile + entities +
recent decisions, cited only on overlap) → router picks provider →
provider answers from chunks only (fallback chain on failure) →
citations with per-signal scores → conversation + memory fact persisted
(+ summary when the thread gets long) → audit log`.

Whole documents are never put into model context.

## Phases

- **Phase 1:** foundation, retrieval, orchestration, approvals,
  Training Centre (local adapter), Decisions, persistent memory, vault.
- **Phase 2 (this release):** embeddings + RRF, knowledge graph, router
  evaluation harness, deeper memory (temporal/conflicts/summaries/
  workflow memory), company profile context.
- **Phase 3 (this release):** background workers (in-process + Celery prod path), approval execution with verification, 10/15 agents, LangGraph orchestration with checkpoints/parallel/conflict handling, DLQ + reliability metrics.
- **Phase 4 (this release):** connector framework (base class, vault-only
  credentials, HMAC-signed OAuth state, verify-before-connected,
  incremental sync with cursor + dedup, tenacity retry, sync logs,
  webhook HMAC verification) + 4 working connectors (Google Workspace,
  Microsoft 365, Slack, GitHub) tested against stub servers; approval-gated
  Slack posts / GitHub issues that execute for real; hourly sync scheduler.
- **Phase 5 (this release):** Training Centre (full) — dataset governance
  (quality reports, schema detection, PII redaction, retention + purge),
  local adapter jobs with progress/logs and full eval (accuracy, macro-F1,
  per-label, RAG recall@k), MLflow-style run tracking in-DB, deployment
  approval gate, A/B routing + completion, drift alerts, deployed adapter
  actually classifying Brain questions, deletion that removes artefacts +
  embeddings, consent gate for cloud/shared training; HF `datasets`
  library; cloud fine-tune definitions (Bedrock/OpenAI/Gemini) + HF LoRA
  definition (requires GPU/infra, honestly failed here); best-of-best
  providers (Claude + Gemini) behind the router, optional, never
  hard-required.
- **Phase 6 (this release — FINAL):** all 15/15 agents implemented
  (Executive, Engineering, Procurement, Operations, Security added with real
  handlers); cross-department workflow templates (retention, product launch,
  quarterly review) as parent + child tasks with one verified outcome;
  proactive monitors (retention/doc-change/integration-health/cost) creating
  real alert tasks, deduped per open alert; KPIs computed from the tenant's
  own CSVs/memos (empty state when no data); governed autonomy policy
  enforced per action (auto vs approval, high always approval); continuous
  eval loop (router eval + training-F1 + drift -> recorded recommendations,
  never auto-applied); agent challenge that flags uncited claims. No new
  third-party dependencies in Phase 6 — it composes Phases 1–5.
