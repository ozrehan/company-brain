# API

Base: `/api/v1`. Auth: `Authorization: Bearer <JWT>` on everything except
`/health`, `/readiness`, `POST /auth/register`, `POST /auth/login`,
`POST /auth/demo`.
All tenant-scoped routes take the workspace id in the path; the caller's
membership is verified server-side (a non-member gets 404).

## Auth
- `POST /auth/register` {email, full_name, password} → token
- `POST /auth/login` → token
- `POST /auth/demo` (no auth, no body) → short-lived demo session {access_token, user_id, email, workspace_id, workspace_name, is_demo, expires_in_minutes: 60}. Mints a fresh demo user + its own seeded demo workspace ("Acme Corp (Demo)", the 5 Acme sample docs). The token carries a `demo` claim and is scoped to that workspace only; the demo user is a `member`, so invite / integrations / vault (all admin) are refused, and demo accounts cannot sign in with a password. Max 100 demo sessions/hour (429 beyond). See `backend/app/demo.py`.
- `GET /auth/me` → {id, email, full_name, is_demo}

## Workspaces
- `POST /workspaces`, `GET /workspaces`, `GET /workspaces/{id}`
- `POST /workspaces/{id}/members` (admin; body {email, role})

## Documents
- `POST /workspaces/{id}/documents` (multipart file; .txt/.md/.csv/.pdf/.docx/.xlsx)
- `GET /workspaces/{id}/documents`, `GET /workspaces/{id}/documents/{docId}`
- `DELETE /workspaces/{id}/documents/{docId}` (admin) — Phase 3: soft-delete only, never hard-deleted; row + chunks kept
- `POST /workspaces/{id}/documents/{docId}/restore` (admin) — restores a soft-deleted document

## Brain
- `POST /workspaces/{id}/brain/ask` {question, top_k?} → {answer, citations[], provider, model, conversation_id} — citations carry per-signal scores (`score` fused RRF, `vector`, `tfidf`, `fts`, `graph_expanded`); a matching company profile is cited as "Company Profile"
- `GET /workspaces/{id}/brain/conversations`, `GET /workspaces/{id}/brain/conversations/{cid}`

## Company profile (Phase 2)
- `GET /workspaces/{id}/profile`, `PUT /workspaces/{id}/profile` (admin) {industry, mission, products[], departments[], goals[], policies[]}
- `GET /workspaces/{id}/profile/context` — compact context block (profile + top entities + recent decisions)

## Tasks (Phase 3: LangGraph state machine, timeline, async)
- `POST /workspaces/{id}/tasks` {objective, idempotency_key?} → task with plan + steps + result. Steps carry `started_at`, `finished_at`, `duration_ms`, `attempts`, `checkpoint`. Task carries `needs_info_question` and `blocked_reason`. Final states: `completed` / `partially_completed` / `failed` / `awaiting_approval` / `blocked_by_permissions` / `needs_info`.
- `POST /workspaces/{id}/tasks/async` → 202 {task, job} — runs in the background worker; poll the task or jobs list
- `GET /workspaces/{id}/tasks`, `GET /workspaces/{id}/tasks/{taskId}`
- `GET /workspaces/{id}/tasks/{taskId}/executions` — verified executions for this task

## Background jobs & workers (Phase 3)
- `GET /workspaces/{id}/jobs`, `GET /workspaces/{id}/jobs/{jobId}` — job kinds: task_run, reindex, training, scheduled_check, export; statuses: queued/running/done/failed/cancelled/dead_letter (DLQ)
- `POST /workspaces/{id}/jobs/{jobId}/cancel` (admin)
- `GET /workspaces/{id}/admin/workers/health` — in-process worker status + Celery availability

## Agents / Models
- `GET /workspaces/{id}/agents` (15 registered, status implemented/planned)
- `GET /workspaces/{id}/models` (providers + configs + router decisions — persisted DB rows first)
- `GET /workspaces/{id}/models/catalog` (all families: Ergo, Nova, Qwen, DeepSeek, Mistral, Gemma, Llama, gpt-oss, Nemotron, local, OpenAI-compatible, **Anthropic Claude, Google Gemini** — each with `context_tokens` and `provider_configured`; plus an "Embeddings (retrieval)" entry reporting the embedding backend actually active)
- `POST /workspaces/{id}/models/route` {task_type, complexity, sensitivity} → provider choice — hard tasks prefer best-first: Ergo (Bedrock) → Claude → Gemini → OpenAI → Ollama → local; sensitive data stays local-only
- `POST /workspaces/{id}/models/configs` (admin) — providers: local|openai|ollama|bedrock|anthropic|gemini
- `POST /workspaces/{id}/models/eval/run` (admin) → 5-task router eval results — each run's detail records `best_available` (configured providers ranked best-first), so comparisons are against the best *available* provider, never one never called
- `GET /workspaces/{id}/models/eval/runs` — recorded eval runs (accuracy/latency/cost)

## Training Centre (Phase 5 — full)
- `POST /workspaces/{id}/training/datasets` {name, source_document_ids, consent_given, examples[], retention_days?, pii_redact?} → dataset + version (awaiting_approval) with `quality_report` (counts, label distribution, dedup, PII) and detected `schema` (tabular docs)
- `GET /workspaces/{id}/training/datasets`
- `POST /workspaces/{id}/training/datasets/{id}/retention` (admin) {retention_days} — retention policy; expired datasets are purged (artefacts + embeddings included)
- `GET /workspaces/{id}/training/datasets/{id}/export`, `DELETE .../datasets/{id}` (admin) — deletion removes job artefact files, run rows and unshared chunk embeddings
- `POST .../datasets/{id}/versions/{vid}/approve|reject` (admin)
- `POST .../datasets/{id}/check-drift` → drift alerts when a new version's label distribution shifts > 0.30; `GET /workspaces/{id}/training/drift-alerts`
- `POST /workspaces/{id}/training/jobs?version_id=...` {name, job_type: local_adapter|cloud_finetune|hf_lora, cloud_provider?: bedrock|openai|gemini|anthropic} — local adapter trains for real (progress, logs, accuracy, macro-F1, per-label P/R/F1, RAG recall@k); cloud jobs carry a USD cost estimate and fail honestly without credentials; `hf_lora` fails honestly without transformers/peft/torch + GPU; `anthropic` cloud fine-tune fails honestly (no fine-tune API). Cloud/HF jobs are blocked without dataset consent (`consent_given`)
- `GET /workspaces/{id}/training/jobs`, `GET /workspaces/{id}/training/jobs/{jobId}/runs` — MLflow-style run records (params + metrics, no MLflow server)
- `POST /workspaces/{id}/training/jobs/{jobId}/request-deploy|approve-deploy|reject-deploy` (admin) — deployment approval gate; deploy is blocked while `pending_approval`/`rejected`
- `POST /workspaces/{id}/training/jobs/{jobId}/deploy|rollback` (admin)
- `POST /workspaces/{id}/training/ab-tests` (admin) {job_a_id, job_b_id, traffic_split_b} — deterministic hash-based routing; `GET .../ab-tests`; `POST .../ab-tests/{id}/complete` {winner_job_id} (deploys winner, rolls back loser) / `cancel`
- A deployed adapter classifies Brain questions: `POST /brain/ask` returns `adapter_label`, `adapter_job_id`, `adapter_confidence`, `ab_variant` when an adapter is deployed / an A/B test is active

## Decisions
- `GET /workspaces/{id}/decisions`
- `POST /workspaces/{id}/decisions/{id}` {decision: approve|reject} (admin)
- `POST /workspaces/{id}/decisions/{id}/outcome` {outcome} (admin) — links a decision to its outcome (Phase 2)

## Memory
- `GET /workspaces/{id}/memory/search?q=...` — keyword + vector + graph search
- `GET /workspaces/{id}/memory/facts`, `POST /workspaces/{id}/memory/facts`
- `GET /workspaces/{id}/memory/entities` (entities + relationships)
- `GET /workspaces/{id}/memory/graph` (Phase 2: nodes + edges)
- `GET /workspaces/{id}/memory/entities/{name}` (Phase 2: neighbours + evidence chunks)
- `GET /workspaces/{id}/memory/conflicts` (Phase 2: contradictory facts, both surfaced)

## Integrations (Phase 4)
- `GET /workspaces/{id}/integrations` (15 systems; each: status, last_sync_at, items_synced, last_error, sync_cursor, has_token)
- `GET /workspaces/{id}/integrations/{provider}` (single connector detail)
- `POST /workspaces/{id}/integrations/connect` {provider, client_id, client_secret} (admin) — stores the OAuth client encrypted in the vault; status becomes `disconnected`, never `connected` (OAuth must still complete)
- `POST /workspaces/{id}/integrations/{provider}/token` {access_token, refresh_token?} (admin) — stores a token, verifies it with a real API call, then status `connected`; bad token → 401, status `error`
- `GET /workspaces/{id}/integrations/{provider}/oauth/start` (admin) — real provider authorization URL (Google via google-auth-oauthlib, Microsoft via msal, Slack/GitHub plain OAuth2 URLs); 400 when no OAuth client is configured
- `GET /webhooks/oauth/{provider}/callback?code&state` — public OAuth callback; state is HMAC-signed and carries the workspace_id; exchanges the code, stores the token encrypted, verifies it, then status `connected`; tampered state → 400, failed exchange/verify → 401
- `POST /workspaces/{id}/integrations/{provider}/sync` (admin) — default: enqueues a persistent worker job (200 + job_id, poll `GET /jobs/{job_id}`); `?mode=sync` runs inline and returns {fetched, new, skipped_duplicates, cursor}. No credentials → 401; planned-only provider → 501
- `GET /workspaces/{id}/integrations/{provider}/sync-logs` — per-run fetched/new/cursor/error
- `POST /workspaces/{id}/integrations/{provider}/disconnect` (admin) — revokes vault credentials for the provider, clears the cursor, status `disconnected`
- `POST /webhooks/slack` — Slack events; HMAC `v0` signature verified (bad → 401, event recorded unprocessed); `url_verification` challenge answered
- `POST /webhooks/github` — GitHub events; HMAC-SHA256 verified (bad → 401); `ping` → `{"msg": "pong"}`
- Approval-gated external posts (Phase 4): tools `slack_post_message` {channel, text} and `github_create_issue` {repo, title, body?} are high-risk — they create an Approval, and approving executes them for real via the connector (verified ExecutionRecord); no token → execution fails, never claimed as posted
- Live sync requires the user's own OAuth credentials (see `.env.example`: `OAUTH_REDIRECT_BASE` must match the URL registered with each provider). Sync against the live services has NOT been tested here — tests use `httpx.MockTransport` stub servers returning real provider JSON; see IMPLEMENTATION_STATUS.md

## Phase 6 — Advanced Autonomy
- `GET /workspaces/{id}/autonomy/workflows` — the 3 workflow templates (retention, product_launch, quarterly_review) with their departments
- `POST /workspaces/{id}/autonomy/workflows/run` {template, objective?} → parent task + one child task per department, single verified outcome; `GET /workflows/runs` — past runs with children
- `GET/POST /workspaces/{id}/autonomy/monitors`, `POST /monitors/{id}/run`, `POST /monitors/run-all` — retention (churn threshold), doc_change, integration_health, cost (budget) monitors; a trigger creates a real alert + a real `needs_info` task, deduped while the alert stays open
- `GET /workspaces/{id}/autonomy/alerts`, `POST /alerts/{id}/acknowledge`
- `GET /workspaces/{id}/autonomy/analytics/kpis` — revenue, pipeline value, retention/churn, ticket volume, open/high-priority tickets, computed from the tenant's own documents; empty list + note when no usable data
- `POST /workspaces/{id}/autonomy/eval/run` — continuous eval loop (router eval + training F1 + drift → recommendations, recorded only); `GET /autonomy/eval/history` — eval runs + recommendations; `POST /eval/recommendations/{id}` {decision} — records the human decision only, never applies a config change automatically
- `POST /workspaces/{id}/autonomy/challenge` {claims: [{text, citations}]} — second-agent check: claims citing a document that exists in this workspace are supported; the rest are flagged with a reason
- `POST /workspaces/{id}/autonomy/policy-check` {action, risk} — enforces the tenant autonomy policy (auto vs approval_required; high always approval, creates an Approval row); `GET /autonomy/policy` — current policy
- Phase 6 metrics: `GET /admin/metrics` now also reports monitors_total/enabled, alerts_open/total, eval_runs_total, eval_recommendations_open

## Admin
- `GET /workspaces/{id}/admin/overview`, `/admin/approvals`, `/admin/audit`, `/admin/metrics` (Phase 3 metrics add jobs, DLQ count, avg step latency, retry rate, executions verified/failed/blocked)
- `POST /workspaces/{id}/admin/approvals/{id}` {decision} — Phase 3: approving EXECUTES the safe subset and returns the verified `execution` record (status/delivery/artefact_path/verified). Re-approving returns 400 and executes nothing twice. `transfer_money` / `change_permissions` are always blocked; `delete_document` needs `confirm: true` in the payload as a second confirmation.
- `GET /workspaces/{id}/admin/executions` — all verified execution records
- `GET /workspaces/{id}/admin/artefacts/{outbox|export}/{filename}` — download a tenant-scoped artefact (path-traversal rejected)
- `GET/PUT /workspaces/{id}/admin/policy` (autonomy policy)
- `GET/POST/DELETE /workspaces/{id}/admin/vault` (metadata only; values never returned)

## Errors
Standard FastAPI errors: 400 validation, 401 unauthenticated,
404 (also used to hide non-member tenants), 413 file too large,
501 not implemented (sync, cloud fine-tuning without cloud), 503 vault/DB not ready.
