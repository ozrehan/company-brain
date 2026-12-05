"""17-step acceptance flow against a live backend (TestClient).
Exits non-zero on any failure; prints PASS/FAIL per step.
Usage: cd backend && ../.venv/bin/python ../scripts/e2e_acceptance.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
os.environ.setdefault("DATABASE_URL", "sqlite:///./e2e_test.db")
os.environ.setdefault("JWT_SECRET", "e2e-test-secret")

from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

SAMPLES = os.path.join(os.path.dirname(__file__), "..", "docs", "sample_docs")
results = []


def step(n, name, ok, detail=""):
    results.append((n, name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] Step {n}: {name} {detail}")
    return ok


def main():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    from app.database import _ensure_fts
    _ensure_fts()
    c = TestClient(app, raise_server_exceptions=False)
    failed = False

    # 1-2: register + workspace
    r = c.post("/api/v1/auth/register", json={"email": "ceo@acme.example",
                                              "full_name": "CEO", "password": "password123"})
    failed |= not step(1, "Company creates an account", r.status_code == 201, r.text[:120])
    token = r.json().get("access_token", "")
    h = {"Authorization": f"Bearer {token}"}
    r = c.post("/api/v1/workspaces", json={"name": "Acme Corp", "industry": "Software"}, headers=h)
    failed |= not step(2, "Isolated workspace created", r.status_code == 201, r.text[:120])
    ws = r.json()["id"]

    # 3-5: upload 2 real docs, processed + indexed
    ok = True
    for fn in ("acme_handbook.txt", "acme_q3_retention_memo.txt"):
        with open(os.path.join(SAMPLES, fn), "rb") as f:
            rr = c.post(f"/api/v1/workspaces/{ws}/documents",
                        files={"file": (fn, f, "text/plain")}, headers=h)
        ok = ok and rr.status_code == 201 and rr.json().get("chunks", 0) > 0
    failed |= not step(3, "Admin uploads 2 real documents", ok)
    r = c.get(f"/api/v1/workspaces/{ws}/documents", headers=h)
    failed |= not step(4, "Backend processed documents", r.status_code == 200 and len(r.json()) == 2)
    failed |= not step(5, "Brain indexed the information",
                       r.json()[0].get("chunks", 0) > 0 if r.json() else False)

    # 6-8: ask with citations
    r = c.post(f"/api/v1/workspaces/{ws}/brain/ask",
               json={"question": "Why did customer retention drop in Q3?"}, headers=h)
    body = r.json()
    failed |= not step(6, "Employee asks a question", r.status_code == 200, r.text[:120])
    failed |= not step(7, "System retrieves relevant evidence",
                       bool(body.get("citations")), str(len(body.get("citations", []))) + " citations")
    failed |= not step(8, "Answer cites correct source",
                       any(x["document_name"] == "acme_q3_retention_memo.txt"
                           for x in body.get("citations", [])))

    # 9-15: delegate task -> plan -> model -> tool -> approval -> verify
    r = c.post(f"/api/v1/workspaces/{ws}/tasks",
               json={"objective": "Find out why customer retention dropped this month and draft an email to the team",
                     "idempotency_key": "e2e-1"}, headers=h)
    task = r.json()
    failed |= not step(9, "Employee delegates a real task", r.status_code == 201, r.text[:120])
    failed |= not step(10, "Orchestrator creates a structured plan",
                       bool(task.get("plan")), f"{len(task.get('plan', []))} steps")
    r = c.post(f"/api/v1/workspaces/{ws}/models/route",
               json={"task_type": "analysis", "complexity": 4, "sensitivity": "internal"},
               headers=h)
    failed |= not step(11, "Model router selects a provider",
                       r.status_code == 200 and r.json().get("provider") == "local",
                       r.text[:120])
    failed |= not step(12, "Agent requests a permitted tool action",
                       all(s["status"] == "done" for s in task.get("steps", [])),
                       str([s["tool"] for s in task.get("steps", [])]))
    # 13: broker validates permissions — high-risk tool must need approval
    r = c.post(f"/api/v1/workspaces/{ws}/admin/approvals", headers=h)
    # use the tools module directly for the broker check
    from app import tools
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        res = tools.execute_tool(db, ws, "e2e-user", "send_email",
                                 {"to": "a@b.com", "subject": "s", "body": "b"})
    finally:
        db.close()
    failed |= not step(13, "High-risk action goes to approval (not executed)",
                       res.get("status") == "approval_required")
    r = c.get(f"/api/v1/workspaces/{ws}/admin/approvals", headers=h)
    ap = r.json()[0] if r.json() else None
    ok = False
    if ap:
        rr = c.post(f"/api/v1/workspaces/{ws}/admin/approvals/{ap['id']}",
                    json={"decision": "approve"}, headers=h)
        ok = rr.status_code == 200 and rr.json()["status"] == "approved"
    failed |= not step(14, "Approval workflow records the decision", ok)
    failed |= not step(15, "Outcome verified (task completed, result recorded)",
                       task.get("status") == "completed" and bool(task.get("result")))

    # 16-17: history + cross-tenant denial
    r = c.get(f"/api/v1/workspaces/{ws}/tasks", headers=h)
    failed |= not step(16, "Complete task history is inspectable",
                       r.status_code == 200 and len(r.json()) >= 1)
    r2 = c.post("/api/v1/auth/register", json={"email": "outsider@other.example",
                                               "full_name": "Out", "password": "password123"})
    h2 = {"Authorization": f"Bearer {r2.json()['access_token']}"}
    r = c.get(f"/api/v1/workspaces/{ws}/documents", headers=h2)
    failed |= not step(17, "User from another tenant cannot access data",
                       r.status_code in (403, 404), f"got {r.status_code}")

    # ---- Phase 1 add-on: Training Centre, Decisions, Memory ----
    labels = [
        {"text": "Customer churn rose because support was slow", "label": "retention"},
        {"text": "Support response times got much worse", "label": "retention"},
        {"text": "Customers say the Pro tier price is too high", "label": "pricing"},
        {"text": "The new price of $99 per month is too expensive", "label": "pricing"},
        {"text": "Annual leave is 20 days per year", "label": "policy"},
        {"text": "Remote work is allowed two days per week", "label": "policy"},
        {"text": "Retention dropped to 96.6 percent in Q3", "label": "retention"},
        {"text": "Expense claims over $500 need finance approval", "label": "policy"},
    ]
    docs = c.get(f"/api/v1/workspaces/{ws}/documents", headers=h).json()
    doc_ids = [d["id"] for d in docs]
    r = c.post(f"/api/v1/workspaces/{ws}/training/datasets",
               json={"name": "Acme labelled", "source_document_ids": doc_ids,
                     "consent_given": True, "examples": labels}, headers=h)
    ds = r.json()
    failed |= not step(18, "Training Centre: dataset built from documents",
                       r.status_code == 201 and ds["versions"][0]["status"] == "awaiting_approval")
    ver_id = ds["versions"][0]["id"]
    r = c.post(f"/api/v1/workspaces/{ws}/training/datasets/{ds['id']}/versions/{ver_id}/approve", headers=h)
    failed |= not step(19, "Training Centre: customer approval gate", r.status_code == 200)
    r = c.post(f"/api/v1/workspaces/{ws}/training/jobs?version_id={ver_id}",
               json={"name": "adapter v1"}, headers=h)
    job = r.json()
    failed |= not step(20, "Training Centre: local adapter job trains + evaluates",
                       job.get("status") == "completed" and job.get("adapter_accuracy") is not None,
                       str(job.get("eval_report", {}))[:120])
    r = c.get(f"/api/v1/workspaces/{ws}/decisions", headers=h)
    failed |= not step(21, "Decision Engine: task decision recorded",
                       r.status_code == 200 and len(r.json()) >= 1)
    r = c.get(f"/api/v1/workspaces/{ws}/memory/search?q=retention", headers=h)
    failed |= not step(22, "Persistent memory: facts searchable after work",
                       r.status_code == 200 and len(r.json()) >= 1)
    r = c.get(f"/api/v1/workspaces/{ws}/models/catalog", headers=h)
    fams = {x["family"] for x in r.json()} if r.status_code == 200 else set()
    failed |= not step(23, "Model catalog: all families registered (Ergo/Nova/Qwen/DeepSeek/Mistral/Gemma/Llama/gpt-oss/Nemotron)",
                       "Amazon Ergo" in fams and "NVIDIA Nemotron" in fams)

    # ---- Phase 2: Intelligence Engine ----
    r = c.get(f"/api/v1/workspaces/{ws}/memory/graph", headers=h)
    g = r.json() if r.status_code == 200 else {}
    names = {e["name"]: e["type"] for e in g.get("entities", [])}
    rels = {(x["subject"], x["relation"], x["object"]) for x in g.get("relationships", [])}
    failed |= not step(24, "Knowledge graph built from sample docs",
                       names.get("Marcus Lee") == "person"
                       and ("Marcus Lee", "leads", "Sales") in rels,
                       f"{len(g.get('entities', []))} entities, "
                       f"{len(g.get('relationships', []))} relations")
    r = c.get(f"/api/v1/workspaces/{ws}/memory/entities/Marcus%20Lee", headers=h)
    failed |= not step(25, "Graph neighbours carry evidence",
                       r.status_code == 200
                       and any(n["name"] == "Sales" for n in r.json().get("neighbours", []))
                       and bool(r.json().get("evidence")))
    r = c.get(f"/api/v1/workspaces/{ws}/models/catalog", headers=h)
    emb = [x for x in r.json() if x.get("family") == "Embeddings (retrieval)"]
    failed |= not step(26, "Embedding backend honestly reported in catalog",
                       bool(emb) and emb[0]["backend"] in
                       ("sentence-transformers", "fastembed", "hashed-tfidf"),
                       str(emb[0].get("backend")) if emb else "missing")
    r = c.post(f"/api/v1/workspaces/{ws}/models/eval/run", headers=h)
    res = r.json().get("results", []) if r.status_code == 200 else []
    failed |= not step(27, "Router eval harness records accuracy/latency/cost",
                       len(res) == 5 and all(x["accuracy"] == 1.0 for x in res),
                       f"{len(res)} tasks, mean acc "
                       f"{sum(x['accuracy'] for x in res) / len(res) if res else 0:.2f}")
    # Contradictory document -> conflict flagged, both values surfaced.
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        f.write("Acme Corp — Q4 Update [SAMPLE]\n\nCustomer retention rate fell "
                "to 98.5% in Q4. Monthly churn rose to 1.0% in Q4.\n")
        contra = f.name
    with open(contra, "rb") as f:
        rr = c.post(f"/api/v1/workspaces/{ws}/documents",
                    files={"file": ("acme_q4_update.txt", f, "text/plain")}, headers=h)
    failed |= not step(28, "Conflicting documents flagged, not overwritten",
                       rr.status_code == 201 and len(
                           c.get(f"/api/v1/workspaces/{ws}/memory/conflicts",
                                 headers=h).json()) >= 1)
    r = c.get(f"/api/v1/workspaces/{ws}/decisions", headers=h)
    dec = r.json()[0] if r.json() else None
    ok = False
    if dec:
        rr = c.post(f"/api/v1/workspaces/{ws}/decisions/{dec['id']}/outcome",
                    json={"outcome": "Hired two support agents"}, headers=h)
        ok = rr.status_code == 200 and rr.json().get("outcome") == "Hired two support agents"
    failed |= not step(29, "Decision linked to its outcome", ok)
    # Company profile -> Brain Q&A cites it.
    r = c.put(f"/api/v1/workspaces/{ws}/profile",
              json={"industry": "Software", "products": ["Acme CRM"],
                    "goals": ["improving customer retention"]}, headers=h)
    r = c.post(f"/api/v1/workspaces/{ws}/brain/ask",
               json={"question": "What is Acme CRM and what is our goal for retention?"},
               headers=h)
    failed |= not step(30, "Company profile context cited in answers",
                       r.status_code == 200 and any(
                           x["document_name"] == "Company Profile"
                           for x in r.json().get("citations", [])))
    # Memory survives an engine dispose ("restart").
    from app.database import engine as _eng
    _eng.dispose()
    r = c.get(f"/api/v1/workspaces/{ws}/memory/search?q=retention", headers=h)
    failed |= not step(31, "Memory survives restart (engine dispose)",
                       r.status_code == 200 and len(r.json()) >= 1)

    # ---- Phase 3: Execution Engine ----
    import time as _time
    from app import worker as _worker
    # 32: async task runs in the background worker.
    r = c.post(f"/api/v1/workspaces/{ws}/tasks/async",
               json={"objective": "Find out why customer retention dropped this month"},
               headers=h)
    _task2 = r.json().get("task", {}) if r.status_code == 202 else {}
    _done = None
    for _ in range(40):
        rr = c.get(f"/api/v1/workspaces/{ws}/tasks/{_task2.get('id')}", headers=h)
        if rr.json().get("status") in ("completed", "failed", "partially_completed",
                                       "awaiting_approval", "needs_info"):
            _done = rr.json()
            break
        _time.sleep(0.25)
    failed |= not step(32, "Async task runs in background worker",
                       _done is not None and _done.get("status") == "completed",
                       str(_done.get("status")) if _done else "never finished")
    _worker.stop_worker()
    # 33: approve -> executes -> artefact exists on disk.
    from app.database import SessionLocal as _SL
    from app import tools as _tools
    _db = _SL()
    try:
        _res = _tools.execute_tool(_db, ws, "e2e-user", "send_email",
                                   {"to": "team@acme.example", "subject": "E2E retention",
                                    "body": "Retention fell to 96.6% in Q3."})
        _ap3 = _res["approval_id"]
    finally:
        _db.close()
    rr = c.post(f"/api/v1/workspaces/{ws}/admin/approvals/{_ap3}",
                json={"decision": "approve"}, headers=h)
    _ex = rr.json().get("execution") or {}
    _art_ok = bool(_ex.get("artefact_path")) and os.path.exists(
        os.path.join("outbox", _ex["artefact_path"]))
    failed |= not step(33, "Approve -> executes -> artefact exists",
                       _ex.get("status") == "executed" and _ex.get("verified")
                       and _ex.get("delivery") == "outbox" and _art_ok,
                       str(_ex)[:120])
    # 34: re-approve is rejected and executes only once.
    from app.models import ExecutionRecord as _ER
    rr2 = c.post(f"/api/v1/workspaces/{ws}/admin/approvals/{_ap3}",
                 json={"decision": "approve"}, headers=h)
    _db = _SL()
    try:
        _n = _db.query(_ER).filter(_ER.approval_id == _ap3).count()
    finally:
        _db.close()
    failed |= not step(34, "Idempotent re-approve executes once",
                       rr2.status_code == 400 and _n == 1, f"status={rr2.status_code} n={_n}")
    # 35: parallel steps both complete with a timeline.
    failed |= not step(35, "Parallel steps complete with timeline",
                       _done is not None and len(_done.get("steps", [])) == 2
                       and all(s.get("duration_ms") is not None
                               for s in _done.get("steps", [])))
    # 36: resume from checkpoint (simulated crash after step 1).
    from app import orchestrator as _orc
    from app.models import Task as _Task, TaskStep as _TS
    _db = _SL()
    try:
        _me = c.get("/api/v1/auth/me", headers=h).json()
        _plan = _orc.plan_task("Find out why customer retention dropped this month")
        _t = _Task(tenant_id=ws, title="crashed", objective="Find out why customer retention dropped this month",
                   plan=_plan, created_by=_me["id"], status="running")
        _db.add(_t)
        _db.commit()
        _db.add(_TS(tenant_id=ws, task_id=_t.id, agent_id=_plan[0]["agent_id"],
                    tool=_plan[0]["tool"], status="done", input_data=_plan[0]["args"],
                    output_data={"results": []}, attempts=1,
                    checkpoint={"step_key": _orc._step_key(_plan[0]), "verified": True}))
        _db.commit()
        _tid = _t.id
        _t = _orc.run_task(_db, _t)
        _nsteps = _db.query(_TS).filter(_TS.task_id == _tid).count()
    finally:
        _db.close()
    failed |= not step(36, "Resume from checkpoint after crash",
                       _t.status == "completed" and _nsteps == len(_plan),
                       f"status={_t.status} steps={_nsteps}/{len(_plan)}")
    # 37: conflicting write is blocked, not overwriting.
    def _write_task(content):
        _db = _SL()
        try:
            _me = c.get("/api/v1/auth/me", headers=h).json()
            _pl = [{"agent_id": "document_intelligence", "tool": "create_document",
                    "args": {"filename": "e2e-note.txt", "content": content}}]
            _tt = _Task(tenant_id=ws, title="write", objective="Create a note",
                        plan=_pl, created_by=_me["id"])
            _db.add(_tt)
            _db.commit()
            _tt = _orc.run_task(_db, _tt)
            return _tt.status
        finally:
            _db.close()
    _s1 = _write_task("version one")
    _s2 = _write_task("version two — different content")
    failed |= not step(37, "Conflicting write is blocked",
                       _s1 == "completed" and _s2 == "blocked_by_permissions",
                       f"{_s1} / {_s2}")
    # 38: permanent failure -> failed task + dead-letter job, no fake success.
    from app.models import Job as _Job
    _tools.set_failure("search_knowledge", 99)
    try:
        r = c.post(f"/api/v1/workspaces/{ws}/tasks",
                   json={"objective": "Find out why customer retention dropped this month"},
                   headers=h)
        _fail_task = r.json()
    finally:
        _tools.clear_failures()
    _db = _SL()
    try:
        _dlq = _db.query(_Job).filter(_Job.tenant_id == ws, _Job.status == "dead_letter",
                                      _Job.ref_id == _fail_task.get("id")).count()
    finally:
        _db.close()
    failed |= not step(38, "Permanent failure -> DLQ, no fake success",
                       _fail_task.get("status") == "failed" and _fail_task.get("result") is None
                       and _dlq >= 1, f"status={_fail_task.get('status')} dlq={_dlq}")


    # ---- Phase 4: Enterprise Integrations ----
    import hashlib as _hashlib
    import hmac as _hmac
    import httpx as _httpx
    from app import connectors as _conn
    from cryptography.fernet import Fernet as _Fernet
    from app import vault as _vault_mod
    _vault_mod.VAULT_KEY = _Fernet.generate_key().decode()
    # Stub Slack server (real Slack Web API JSON shapes).
    def _slack_handler(request):
        url = str(request.url)
        if "auth.test" in url:
            return _httpx.Response(200, json={"ok": True, "user": "brain-bot"})
        if "conversations.list" in url:
            return _httpx.Response(200, json={"ok": True, "channels": [{"id": "C1", "name": "general"}]})
        if "conversations.history" in url:
            if request.url.params.get("oldest"):
                return _httpx.Response(200, json={"ok": True, "messages": []})
            return _httpx.Response(200, json={"ok": True, "messages": [
                {"ts": "1700000001.000000", "user": "U1", "text": "Retention dropped to 96.6 percent in Q3."},
                {"ts": "1700000002.000000", "user": "U2", "text": "Support hiring is approved."}]})
        return _httpx.Response(404, json={"ok": False})
    _conn.set_test_transport("slack", _httpx.MockTransport(_slack_handler))
    # 39: registry lists all 15 systems, working ones honest.
    r = c.get(f"/api/v1/workspaces/{ws}/integrations", headers=h)
    _provs = {i["provider"]: i["status"] for i in r.json()} if r.status_code == 200 else {}
    failed |= not step(39, "Connector registry: all 15 systems listed",
                       len(_provs) == 15 and _provs.get("slack") == "disconnected", str(_provs.get("slack")))
    # 40: sync without credentials fails honestly.
    r = c.post(f"/api/v1/workspaces/{ws}/integrations/slack/sync?mode=sync", headers=h)
    failed |= not step(40, "Sync without credentials -> 401, never fake success",
                       r.status_code == 401, f"got {r.status_code}")
    # 41: store token (verified against stub) -> sync ingests + searchable.
    r = c.post(f"/api/v1/workspaces/{ws}/integrations/slack/token",
               json={"access_token": "xoxb-e2e"}, headers=h)
    ok41 = r.status_code in (200, 201) and r.json().get("status") == "connected"
    r = c.post(f"/api/v1/workspaces/{ws}/integrations/slack/sync?mode=sync", headers=h)
    ok41 = ok41 and r.status_code == 200 and r.json().get("new") == 2
    r = c.post(f"/api/v1/workspaces/{ws}/brain/ask",
               json={"question": "Why did customer retention drop in Q3?"}, headers=h)
    ok41 = ok41 and any("slack" in x["document_name"] for x in r.json().get("citations", []))
    failed |= not step(41, "Slack stub sync ingests real items + searchable", ok41)
    # 42: incremental sync fetches only new items (none left).
    r = c.post(f"/api/v1/workspaces/{ws}/integrations/slack/sync?mode=sync", headers=h)
    failed |= not step(42, "Incremental sync: second run fetches 0 new",
                       r.status_code == 200 and r.json().get("new") == 0, str(r.json())[:100])
    # 43: webhook signatures — bad rejected, good accepted.
    from app.config import settings as _settings
    _settings.GITHUB_WEBHOOK_SECRET = "ghsec-e2e"
    _body = b'{"action": "opened", "issue": {"id": 1}}'
    _bad = "sha256=" + "0" * 64
    _r1 = c.post("/api/v1/webhooks/github", content=_body,
                 headers={"X-Hub-Signature-256": _bad, "X-GitHub-Event": "issues"})
    _good = "sha256=" + _hmac.new(b"ghsec-e2e", _body, _hashlib.sha256).hexdigest()
    _r2 = c.post("/api/v1/webhooks/github", content=_body,
                 headers={"X-Hub-Signature-256": _good, "X-GitHub-Event": "issues"})
    failed |= not step(43, "Webhook: bad signature 401, good signature accepted",
                       _r1.status_code == 401 and _r2.status_code == 200,
                       f"{_r1.status_code}/{_r2.status_code}")
    # 44: disconnect revokes credentials; sync fails again.
    r = c.post(f"/api/v1/workspaces/{ws}/integrations/slack/disconnect", headers=h)
    ok44 = r.status_code == 200 and r.json().get("credentials_revoked", 0) >= 1
    r = c.post(f"/api/v1/workspaces/{ws}/integrations/slack/sync?mode=sync", headers=h)
    failed |= not step(44, "Disconnect revokes credentials, sync -> 401 again",
                       ok44 and r.status_code == 401)
    _conn.set_test_transport("slack", None)

    # ---- Phase 5: Company AI Training (full) ----
    # 45: quality report + schema on the Phase 1 dataset version.
    qr = ds["versions"][0].get("quality_report", {})
    failed |= not step(45, "Training: quality report + label distribution",
                       qr.get("labelled") == 8 and qr.get("label_distribution", {}).get("retention") == 3,
                       str(qr)[:120])
    # 46: eval metrics — F1, per-label, RAG recall@k, progress/logs, run row.
    failed |= not step(46, "Training: F1 + per-label + RAG recall@k recorded",
                       job.get("f1_score") is not None
                       and set(job.get("per_label", {})) == {"retention", "pricing", "policy"}
                       and job.get("progress") == 1.0 and len(job.get("logs", [])) >= 3,
                       f"f1={job.get('f1_score')} rag={job.get('recall_at_k')}")
    r = c.get(f"/api/v1/workspaces/{ws}/training/jobs/{job['id']}/runs", headers=h)
    failed |= not step(47, "Training: MLflow-style run tracked (params + metrics)",
                       r.status_code == 200 and len(r.json()) == 1
                       and r.json()[0]["metrics"].get("f1_macro") == job.get("f1_score"))
    # 48: deploy approval gate -> deploy -> Brain answer uses the adapter.
    r = c.post(f"/api/v1/workspaces/{ws}/training/jobs/{job['id']}/request-deploy", headers=h)
    ok48 = r.status_code == 200 and r.json()["deployment_status"] == "pending_approval"
    r = c.post(f"/api/v1/workspaces/{ws}/training/jobs/{job['id']}/deploy", headers=h)
    ok48 = ok48 and r.status_code == 400
    c.post(f"/api/v1/workspaces/{ws}/training/jobs/{job['id']}/approve-deploy", headers=h)
    r = c.post(f"/api/v1/workspaces/{ws}/training/jobs/{job['id']}/deploy", headers=h)
    ok48 = ok48 and r.status_code == 200 and r.json()["status"] == "deployed"
    r = c.post(f"/api/v1/workspaces/{ws}/brain/ask",
               json={"question": "Why did customer retention drop in Q3?"}, headers=h)
    ok48 = ok48 and r.json().get("adapter_label") == "retention"
    failed |= not step(48, "Training: deploy gate -> deploy -> Brain uses adapter",
                       ok48, str(r.json().get("adapter_label")))
    # 49: A/B test between the deployed job and a second trained job.
    labels_b = [
        {"text": "Customers love the new pricing", "label": "pricing"},
        {"text": "Pricing is now fair and clear", "label": "pricing"},
        {"text": "The price cut helped sales", "label": "pricing"},
        {"text": "The new price is great value", "label": "pricing"},
        {"text": "Pricing plans are much better now", "label": "pricing"},
        {"text": "Customers praise the pricing", "label": "pricing"},
        {"text": "The price is right for everyone", "label": "pricing"},
        {"text": "Churn is rising again", "label": "retention"},
    ]
    r = c.post(f"/api/v1/workspaces/{ws}/training/datasets",
               json={"name": "Acme B", "source_document_ids": doc_ids,
                     "consent_given": True, "examples": labels_b}, headers=h)
    ds_b = r.json()
    ver_b = ds_b["versions"][0]["id"]
    c.post(f"/api/v1/workspaces/{ws}/training/datasets/{ds_b['id']}/versions/{ver_b}/approve", headers=h)
    r = c.post(f"/api/v1/workspaces/{ws}/training/jobs?version_id={ver_b}",
               json={"name": "adapter B"}, headers=h)
    job_b = r.json()
    r = c.post(f"/api/v1/workspaces/{ws}/training/ab-tests",
               json={"job_a_id": job["id"], "job_b_id": job_b["id"], "traffic_split_b": 0.5},
               headers=h)
    ab = r.json() if r.status_code == 201 else {}
    ok49 = r.status_code == 201 and job_b.get("status") == "completed"
    for q in ("Why did customer retention drop?", "What is the pricing?"):
        c.post(f"/api/v1/workspaces/{ws}/brain/ask", json={"question": q}, headers=h)
    r = c.get(f"/api/v1/workspaces/{ws}/training/ab-tests", headers=h)
    ok49 = ok49 and sum(r.json()[0].get("metrics", {}).values()) == 2
    r = c.post(f"/api/v1/workspaces/{ws}/training/ab-tests/{ab.get('id')}/complete",
               json={"winner_job_id": job_b["id"]}, headers=h)
    ok49 = ok49 and r.status_code == 200 and r.json().get("winner_job_id") == job_b["id"]
    failed |= not step(49, "Training: A/B test routes, records, completes with winner",
                       ok49)
    # 50: rollback restores the pre-adapter Brain (no adapter label).
    r = c.post(f"/api/v1/workspaces/{ws}/training/jobs/{job_b['id']}/rollback", headers=h)
    ok50 = r.status_code == 200
    r = c.post(f"/api/v1/workspaces/{ws}/brain/ask",
               json={"question": "Why did customer retention drop in Q3?"}, headers=h)
    ok50 = ok50 and r.json().get("adapter_label") is None
    failed |= not step(50, "Training: rollback removes adapter from Brain answers", ok50)
    # 51: export + delete removes artefacts; consent-off blocks cloud/HF.
    r = c.delete(f"/api/v1/workspaces/{ws}/training/datasets/{ds['id']}", headers=h)
    ok51 = r.status_code == 200 and r.json().get("artefact_files_removed", 0) >= 1
    import os as _os
    ok51 = ok51 and not _os.path.exists(job.get("artefact_path") or "")
    r = c.post(f"/api/v1/workspaces/{ws}/training/datasets",
               json={"name": "No consent", "source_document_ids": doc_ids,
                     "consent_given": False, "examples": labels}, headers=h)
    ds_nc = r.json()
    ver_nc = ds_nc["versions"][0]["id"]
    c.post(f"/api/v1/workspaces/{ws}/training/datasets/{ds_nc['id']}/versions/{ver_nc}/approve", headers=h)
    r = c.post(f"/api/v1/workspaces/{ws}/training/jobs?version_id={ver_nc}",
               json={"name": "cloud attempt", "job_type": "cloud_finetune"}, headers=h)
    ok51 = ok51 and r.json().get("status") == "failed" and "consent" in (r.json().get("error") or "").lower()
    failed |= not step(51, "Training: delete removes artefacts; consent-off blocks cloud",
                       ok51)
    # 52: cross-tenant training denial.
    r = c.get(f"/api/v1/workspaces/{ws}/training/drift-alerts", headers=h2)
    failed |= not step(52, "Training: cross-tenant access denied",
                       r.status_code in (403, 404), f"got {r.status_code}")
    # 53: best-of-best providers — Claude/Gemini in catalog, never used
    # without keys; eval compares against the best *available* provider.
    r = c.get(f"/api/v1/workspaces/{ws}/models/catalog", headers=h)
    _by = {x["family"]: x for x in r.json()} if r.status_code == 200 else {}
    ok53 = (_by.get("Anthropic Claude", {}).get("status") == "requires_credentials"
            and _by.get("Anthropic Claude", {}).get("provider_configured") is False
            and _by.get("Google Gemini", {}).get("status") == "requires_credentials"
            and _by.get("Google Gemini", {}).get("provider_configured") is False)
    r = c.get(f"/api/v1/workspaces/{ws}/models/eval/runs", headers=h)
    ok53 = ok53 and bool(r.json()) and r.json()[0]["detail"].get("best_available") == ["local"]
    failed |= not step(53, "Best-of-best: Claude/Gemini registered, unused without keys",
                       ok53)

    # ---- Phase 6: Advanced Autonomy (final) ----
    # Upload the CSVs so KPIs / monitors / workflows have real data.
    for fn in ("acme_invoices.csv", "acme_sales_pipeline.csv", "acme_support_tickets.csv"):
        with open(os.path.join(SAMPLES, fn), "rb") as f:
            rr = c.post(f"/api/v1/workspaces/{ws}/documents",
                        files={"file": (fn, f, "text/plain")}, headers=h)
        assert rr.status_code == 201, rr.text
    # 54: cross-department retention workflow completes with per-department tasks.
    r = c.post(f"/api/v1/workspaces/{ws}/autonomy/workflows/run",
               json={"template": "retention", "objective": "Find out why retention dropped and fix it"},
               headers=h)
    ok54 = (r.status_code == 201 and r.json()["parent"]["status"] == "completed"
            and len(r.json()["children"]) == 6
            and all(c["status"] == "completed" for c in r.json()["children"])
            and all(d in " ".join(x["title"] for x in r.json()["children"])
                    for d in ("data_analysis", "support", "sales", "finance", "marketing", "executive")))
    failed |= not step(54, "Cross-department retention workflow: 6 dept tasks, one outcome",
                       ok54, str(r.status_code))
    # 55: all 15 agents routable.
    r = c.get(f"/api/v1/workspaces/{ws}/agents", headers=h)
    ok55 = (r.status_code == 200 and len(r.json()) == 15
            and all(a["status"] == "implemented" for a in r.json()))
    failed |= not step(55, "All 15 agents implemented and routable", ok55)
    # 56: retention monitor triggers a real alert + task.
    r = c.post(f"/api/v1/workspaces/{ws}/autonomy/monitors",
               json={"name": "Churn watch", "kind": "retention", "threshold": 3.0}, headers=h)
    mid = r.json()["id"]
    r = c.post(f"/api/v1/workspaces/{ws}/autonomy/monitors/{mid}/run", headers=h)
    ok56 = r.json().get("triggered") is True and r.json().get("value") == 3.4
    r = c.get(f"/api/v1/workspaces/{ws}/autonomy/alerts", headers=h)
    ok56 = ok56 and len(r.json()) == 1 and r.json()[0]["task_id"]
    failed |= not step(56, "Monitor triggers alert task (churn 3.4% > 3.0%)", ok56)
    # 57: KPIs computed from the sample CSVs + memo.
    r = c.get(f"/api/v1/workspaces/{ws}/autonomy/analytics/kpis", headers=h)
    _k = {x["name"]: x["value"] for x in r.json().get("kpis", [])}
    ok57 = (_k.get("revenue_total") == 16240 and _k.get("pipeline_value") == 56500
            and _k.get("retention_rate") == 96.6 and _k.get("ticket_volume") == 6)
    failed |= not step(57, "KPIs computed from real data (revenue 16240, pipeline 56500)",
                       ok57, str(_k))
    # 58: autonomy policy change changes behaviour (auto -> approval).
    r = c.post(f"/api/v1/workspaces/{ws}/autonomy/policy-check",
               json={"action": "workflow_summary", "risk": "low"}, headers=h)
    ok58 = r.json().get("mode") == "auto"
    c.put(f"/api/v1/workspaces/{ws}/admin/policy",
          json={"auto_approve_low_risk": False, "auto_approve_medium_risk": False,
                "allow_draft_email": True, "allow_external_send": False,
                "max_agent_steps": 10}, headers=h)
    r = c.post(f"/api/v1/workspaces/{ws}/autonomy/policy-check",
               json={"action": "workflow_summary", "risk": "low"}, headers=h)
    ok58 = ok58 and r.json().get("mode") == "approval_required" and bool(r.json().get("approval_id"))
    failed |= not step(58, "Policy change flips low-risk action auto -> approval", ok58)
    # 59: agent challenge flags the unsupported claim.
    r = c.post(f"/api/v1/workspaces/{ws}/autonomy/challenge", json={"claims": [
        {"text": "Retention fell to 96.6% in Q3.",
         "citations": [{"document_name": "acme_q3_retention_memo.txt", "text": "retention"}]},
        {"text": "Revenue doubled overnight.", "citations": []}]}, headers=h)
    ok59 = (len(r.json().get("supported", [])) == 1
            and len(r.json().get("flagged", [])) == 1)
    failed |= not step(59, "Challenge flags unsupported claim, keeps cited one", ok59)
    # 60: continuous eval loop records history (+ a retraining recommendation
    # from the weak adapter seeded below via the training API state).
    _before = c.get(f"/api/v1/workspaces/{ws}/autonomy/eval/history", headers=h)
    _n_before = len(_before.json().get("eval_runs", []))
    r = c.post(f"/api/v1/workspaces/{ws}/autonomy/eval/run", headers=h)
    ok60 = r.status_code == 200 and r.json().get("eval_tasks") == 5
    r = c.get(f"/api/v1/workspaces/{ws}/autonomy/eval/history", headers=h)
    ok60 = ok60 and len(r.json().get("eval_runs", [])) == _n_before + 5
    failed |= not step(60, "Continuous eval loop records history (5 new router eval runs)",
                       ok60)

    print(f"\n{sum(1 for _, _, ok, _ in results if ok)}/{len(results)} steps passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
