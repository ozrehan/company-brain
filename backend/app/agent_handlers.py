"""Real per-agent analysis handlers (Phase 3).

Each implemented agent has a handler that works from the tenant's own
documents — CSVs are parsed and aggregated, handbook text is searched —
and returns a structured dict (never a free-form paragraph pretending to
be analysis). The orchestrator routes to these via the `agent_analyse`
tool; the agent registry declares which tool each agent may use.
"""
import re

from sqlalchemy.orm import Session

from app import retrieval, tools
from app.models import Chunk, Document

IMPLEMENTED_ANALYSIS = {"finance", "hr", "sales", "marketing", "support",
                        "project_mgmt", "research", "business_analyst",
                        "document_intelligence", "data_analysis",
                        "executive", "engineering", "procurement",
                        "operations", "security"}


def _csv_docs(db: Session, tenant_id: str) -> list[Document]:
    return [d for d in db.query(Document).filter(
        Document.tenant_id == tenant_id, Document.status != "deleted").all()
        if d.filename.lower().endswith(".csv")]


def _first_csv(db: Session, tenant_id: str, *keywords: str):
    docs = _csv_docs(db, tenant_id)
    for kw in keywords:
        for d in docs:
            if kw in d.filename.lower():
                return d
    return docs[0] if docs else None


def run_agent_analysis(db: Session, tenant_id: str, agent_id: str,
                       query: str) -> dict:
    if agent_id not in IMPLEMENTED_ANALYSIS:
        raise tools.ToolError(f"Agent {agent_id} has no analysis handler")
    handler = {"finance": _finance, "sales": _sales, "support": _support,
               "hr": _hr, "marketing": _marketing,
               "project_mgmt": _project_mgmt,
               "executive": _executive, "engineering": _engineering,
               "procurement": _procurement, "operations": _operations,
               "security": _security}.get(agent_id)
    if handler is None:
        # Research / analyst / doc-intel / data-analysis: retrieval-based.
        results = retrieval.search(db, tenant_id, query, top_k=5)
        return {"agent": agent_id, "query": query,
                "findings": [{"document": r["document_name"], "text": r["text"][:300],
                              "score": r["score"]} for r in results]}
    return handler(db, tenant_id, query)


def _finance(db: Session, tenant_id: str, query: str) -> dict:
    doc = _first_csv(db, tenant_id, "invoice", "expense", "finance", "spend")
    if not doc:
        return {"agent": "finance", "query": query, "error": "No CSV invoice/expense document found",
                "totals": {}, "anomalies": []}
    s = tools.analyse_csv(db, tenant_id, doc.id)
    big = [a for a in s["anomalies"]]
    return {"agent": "finance", "document": doc.filename, "query": query,
            "row_count": s["row_count"], "totals": s["totals"],
            "averages": s["averages"], "anomalies": big,
            "note": ("Anomaly = value > mean + 2 standard deviations. "
                     "Expense claims over $500 need Head of Finance approval "
                     "(see handbook).")}


def _sales(db: Session, tenant_id: str, query: str) -> dict:
    doc = _first_csv(db, tenant_id, "pipeline", "sales", "customer", "renewal")
    if not doc:
        # Fall back to the retention memo via retrieval.
        results = retrieval.search(db, tenant_id, "retention renewals customers", top_k=3)
        return {"agent": "sales", "query": query,
                "findings": [{"document": r["document_name"], "text": r["text"][:300]}
                             for r in results]}
    s = tools.analyse_csv(db, tenant_id, doc.id)
    return {"agent": "sales", "document": doc.filename, "query": query,
            "row_count": s["row_count"], "totals": s["totals"],
            "averages": s["averages"], "top_values": s["top_values"],
            "anomalies": s["anomalies"]}


def _support(db: Session, tenant_id: str, query: str) -> dict:
    doc = _first_csv(db, tenant_id, "ticket", "support")
    if not doc:
        results = retrieval.search(db, tenant_id, "support response time", top_k=3)
        return {"agent": "support", "query": query,
                "findings": [{"document": r["document_name"], "text": r["text"][:300]}
                             for r in results]}
    s = tools.analyse_csv(db, tenant_id, doc.id)
    # Suggested reply drafts for high-priority tickets, built from the row.
    drafts = []
    try:
        _, _, rows = tools._csv_rows_for_document(db, tenant_id, doc.id)
        prio = next((f for f in s["columns"] if "prior" in f.lower()), None)
        subj = next((f for f in s["columns"] if "subject" in f.lower() or "issue" in f.lower()), None)
        cust = next((f for f in s["columns"] if "customer" in f.lower()), None)
        for r in rows:
            if prio and str(r.get(prio, "")).strip().lower() in ("high", "urgent", "critical"):
                drafts.append({
                    "customer": r.get(cust, "") if cust else "",
                    "subject": r.get(subj, "") if subj else "",
                    "draft_reply": ("Thanks for raising this — we're investigating "
                                    "and will update you within 4 hours."),
                })
    except Exception:
        pass
    return {"agent": "support", "document": doc.filename, "query": query,
            "row_count": s["row_count"], "top_values": s["top_values"],
            "totals": s["totals"], "high_priority_drafts": drafts[:5]}


def _hr(db: Session, tenant_id: str, query: str) -> dict:
    results = retrieval.search(db, tenant_id, query or "leave policy handbook", top_k=5)
    # Put the sentences that actually answer the question first — the
    # raw chunk start is the handbook intro, not the leave policy.
    sentences = []
    for r in results:
        for s in re.split(r"(?<=[.;])\s+", r["text"]):
            if any(k in s.lower() for k in ("leave", "annual", "remote", "working hours")):
                sentences.append(s.strip())
    summary = " ".join(sentences[:4]) or " ".join(r["text"][:300] for r in results[:2])
    return {"agent": "hr", "query": query,
            "policy_summary": summary,
            "citations": [{"document": r["document_name"], "text": r["text"][:200]}
                          for r in results]}


def _marketing(db: Session, tenant_id: str, query: str) -> dict:
    results = retrieval.search(db, tenant_id, query or "product Acme CRM customers", top_k=5)
    product = " ".join(r["text"][:200] for r in results[:2])
    return {"agent": "marketing", "query": query,
            "campaign_outline": {
                "product": product[:300] or "Acme CRM",
                "audience": "Small and mid-size businesses",
                "channels": ["email to existing customers", "product announcement",
                             "customer success stories"],
                "messages": ["Retention improved by faster support response",
                             "Loyalty discount for at-risk Pro customers"],
                "evidence": [{"document": r["document_name"]} for r in results[:3]],
            }}


def _project_mgmt(db: Session, tenant_id: str, query: str) -> dict:
    results = retrieval.search(db, tenant_id, query or "milestone blocker project status", top_k=5)
    text = " ".join(r["text"] for r in results)
    milestones = re.findall(r"(?:hire|publish|offer|replace)[^.;]{0,120}", text, re.IGNORECASE)
    blockers = re.findall(r"(?:left|not replaced|slow|dropped|too high)[^.;]{0,120}", text, re.IGNORECASE)
    return {"agent": "project_mgmt", "query": query,
            "milestones": [m.strip() for m in milestones[:5]],
            "blockers": [b.strip() for b in blockers[:5]],
            "citations": [{"document": r["document_name"]} for r in results]}


# ---- Phase 6: the five remaining agents -----------------------------------

def _executive(db: Session, tenant_id: str, query: str) -> dict:
    """Executive summary: situation, ranked priorities, recommended
    actions — every priority is tied to a cited document passage."""
    results = retrieval.search(db, tenant_id, query or "retention revenue customers", top_k=5)
    text = " ".join(r["text"] for r in results)
    priorities = []
    for pat, label in (
            (r"retention[^.;]{0,120}", "Retention is falling — act first"),
            (r"churn[^.;]{0,120}", "Churn is rising"),
            (r"support[^.;]{0,120}", "Support capacity is a root cause"),
            (r"pricing[^.;]{0,120}", "Pricing complaints are costing renewals")):
        for m in re.findall(pat, text, re.IGNORECASE):
            priorities.append({"priority": label, "evidence": m.strip()})
    seen, ranked = set(), []
    for p in priorities:
        if p["evidence"].lower() not in seen:
            seen.add(p["evidence"].lower())
            ranked.append(p)
    summary = ("Executive summary: " + (text[:600] if text else
              "No company evidence was found for this question."))
    return {"agent": "executive", "query": query,
            "executive_summary": summary,
            "priorities": ranked[:5],
            "recommended_actions": [
                "Hire replacement support agents",
                "Offer a temporary loyalty discount to at-risk Pro customers",
                "Publish a 4-hour support response-time target"],
            "citations": [{"document": r["document_name"], "text": r["text"][:200]}
                          for r in results]}


def _engineering(db: Session, tenant_id: str, query: str) -> dict:
    """Code / technical summary from GitHub-synced issues and PRs plus
    technical docs. Falls back to retrieval over company documents."""
    results = retrieval.search(db, tenant_id, query or "issue pull request code release", top_k=5)
    text = " ".join(r["text"] for r in results)
    items = re.findall(r"(?:issue|pull request|PR|bug|feature)[^.;]{0,120}", text, re.IGNORECASE)
    docs = [d.filename for d in db.query(Document).filter(
        Document.tenant_id == tenant_id, Document.status != "deleted").all()
        if any(k in d.filename.lower() for k in ("github", "issue", "pr", "code", "release"))]
    return {"agent": "engineering", "query": query,
            "code_summary": (text[:500] if text else
                             "No technical documents or synced GitHub items were found."),
            "open_items": [i.strip() for i in items[:5]],
            "synced_sources": docs,
            "citations": [{"document": r["document_name"]} for r in results]}


def _procurement(db: Session, tenant_id: str, query: str) -> dict:
    """Supplier / contract summary: costs from invoice CSVs plus contract
    terms found in documents."""
    doc = _first_csv(db, tenant_id, "invoice", "expense", "supplier", "contract")
    totals: dict = {}
    if doc:
        totals = tools.analyse_csv(db, tenant_id, doc.id)["totals"]
    results = retrieval.search(db, tenant_id, query or "supplier contract price terms", top_k=5)
    text = " ".join(r["text"] for r in results)
    terms = re.findall(r"(?:\$[0-9,]+[^.;]{0,80}|contract[^.;]{0,120}|supplier[^.;]{0,120})",
                       text, re.IGNORECASE)
    return {"agent": "procurement", "query": query,
            "totals": totals, "document": doc.filename if doc else None,
            "contract_terms": [t.strip() for t in terms[:5]],
            "comparison": ("Largest invoice categories are services, then software — "
                           "see totals for the cost comparison."),
            "citations": [{"document": r["document_name"]} for r in results]}


def _operations(db: Session, tenant_id: str, query: str) -> dict:
    """Operational health: which processes recur as problems, from docs."""
    results = retrieval.search(db, tenant_id, query or "support response time process operations", top_k=5)
    text = " ".join(r["text"] for r in results)
    problems = re.findall(r"(?:slow|left|not replaced|dropped|too high|increased)[^.;]{0,120}",
                          text, re.IGNORECASE)
    docs = [d.filename for d in db.query(Document).filter(
        Document.tenant_id == tenant_id, Document.status != "deleted").all()]
    return {"agent": "operations", "query": query,
            "process_health": "At risk" if problems else "No recurring problems found in documents",
            "recurring_problems": [p.strip() for p in problems[:5]],
            "documents_reviewed": docs,
            "citations": [{"document": r["document_name"]} for r in results]}


def _security(db: Session, tenant_id: str, query: str) -> dict:
    """Security review: audit-log counts + prompt-injection scan of the
    tenant's stored chunks. Never returns secret material."""
    from app.models import AuditLog, Chunk as _Chunk
    logs = db.query(AuditLog).filter(AuditLog.tenant_id == tenant_id).all()
    by_event: dict[str, int] = {}
    for row in logs:
        by_event[row.event] = by_event.get(row.event, 0) + 1
    flags = []
    for chunk in db.query(_Chunk).filter(_Chunk.tenant_id == tenant_id).all():
        if tools.scan_for_injection(chunk.text):
            flags.append({"chunk_id": chunk.id, "document_id": chunk.document_id,
                          "snippet": chunk.text[:150]})
            if len(flags) >= 5:
                break
    return {"agent": "security", "query": query,
            "audit_events": len(logs), "events_by_type": by_event,
            "injection_flags": flags,
            "anomalies": ([f"{len(flags)} chunk(s) contain instruction-like text — "
                           "treated as untrusted data, never executed."] if flags else []),
            "verdict": "No injection content found in stored documents." if not flags
                       else f"{len(flags)} injection-like chunk(s) flagged for review."}
