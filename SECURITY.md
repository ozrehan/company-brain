# Security

## Threat model

- **Cross-tenant data access** — the primary risk. Mitigated by
  `tenant_id` on every row, server-side membership checks on every
  endpoint, and tenant-isolation tests that assert 403/404 for cross-tenant
  reads (documents, tasks, conversations, training data, memory, admin).
- **Prompt injection via documents/tool output** — uploaded documents,
  emails and tool outputs are untrusted data. `tools.scan_for_injection`
  flags instruction-like content; the Brain annotates flagged answers and
  never acts on embedded instructions. Policy checks live outside the model.
- **Credential theft** — secrets are Fernet-encrypted at rest (vault),
  never logged, never returned by APIs, never put in prompts. Short-lived
  JWTs; bcrypt password hashing.
- **Unrestricted tool execution** — the model cannot run shell commands or
  raw SQL. Only allowlisted tools, validated arguments, permission checks,
  and approval gates for high-risk actions (send email, delete, money,
  permission changes).
- **IDOR / tenant spoofing** — `tenant_id` is never trusted from the
  frontend; it is derived from JWT membership.
- **Fake integrations** — no integration is reported connected until auth
  and sync actually succeed; sync returns 501 in Phase 1.

## Controls implemented

RBAC (owner/admin/member/viewer), JWT auth, bcrypt, input validation
(Pydantic v2), upload validation (size/type allowlist + magic bytes),
SHA-256 dedup, PII flagging, append-only audit log, approval workflows,
autonomy policy, encrypted vault, structured logging, health/readiness.

## Not yet implemented (manual review required)

- SSO / MFA (architecture supports it; no provider wired).
- Postgres RLS enforcement (DDL + policy comments provided; enable per
  deployment and test — see `migrations/001_init_postgres.sql`).
- Rate limiting, dependency vulnerability scanning in CI, backup/DR runbook.
- Independent security audit, SOC 2 / ISO 27001 / GDPR assessments —
  **no compliance is claimed**.
- `JWT_SECRET` and `VAULT_KEY` must be set to strong random values in prod;
  the dev defaults are unsafe and must never be used in production.

## Secrets

No real secrets are in this repo. `.env.example` lists every variable with
no values. Rotate `JWT_SECRET`/`VAULT_KEY` if ever exposed.
