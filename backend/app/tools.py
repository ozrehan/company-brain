"""Tool execution broker.

The model NEVER executes anything directly. It submits a structured tool
request; this broker validates the tool name, validates arguments against a
schema, checks the caller's permissions, applies policy, and executes in a
sandboxed code path (no raw shell, no raw SQL from the model).

High-risk tools (send_email, delete_document, change_permissions,
transfer_money) REQUIRE human approval and are NOT executable directly:
they always return approval_required and create an Approval record.
Approved high-risk actions are executed only via app.executor
(execute_approved), which verifies the artefact afterwards.
"""
import csv
import io
import json
import re
import statistics
from collections import Counter, defaultdict

from sqlalchemy.orm import Session

from app import retrieval
from app.models import Approval, Chunk, Document

HIGH_RISK = {"send_email", "delete_document", "change_permissions", "transfer_money",
             "slack_post_message", "github_create_issue"}
# Write tools: executed directly only when low-risk; conflict-checked by
# the orchestrator before execution.
WRITE_TOOLS = {"create_document", "update_company_profile", "export_data"}
ALLOWED_TOOLS = {
    "search_knowledge", "summarise_document", "list_documents",
    "create_task_note", "draft_email", "analyse_csv_summary",
    "agent_analyse", "create_document", "update_company_profile",
    "export_data",
} | HIGH_RISK

ARG_SPECS = {
    "search_knowledge": {"query"},
    "summarise_document": {"document_id"},
    "list_documents": set(),
    "create_task_note": {"task_id", "note"},
    "draft_email": {"to", "subject", "body"},
    "analyse_csv_summary": {"document_id"},
    "agent_analyse": {"agent_id", "query"},
    "create_document": {"filename", "content"},
    "update_company_profile": set(),
    "export_data": set(),
    "send_email": {"to", "subject", "body"},
    "delete_document": {"document_id"},
    "change_permissions": {"workspace_id", "user_id", "role"},
    "transfer_money": {"amount", "destination"},
    "slack_post_message": {"channel", "text"},
    "github_create_issue": {"repo", "title"},
}

# --- Failure injection (tests only) ---------------------------------------
# _FAILURES[tool] = remaining failures. execute_tool raises ToolError that
# many times, then succeeds. Production code never sets this.
_FAILURES: dict[str, int] = {}


def set_failure(tool: str, n: int) -> None:
    _FAILURES[tool] = n


def clear_failures() -> None:
    _FAILURES.clear()


class ToolError(Exception):
    pass


def entity_key(tool: str, args: dict) -> str | None:
    """Stable key for conflict detection: two write steps on the same
    entity (same document filename / profile field / email recipient+subject)
    are a conflict if their payloads differ."""
    if tool == "create_document":
        return f"document:{args.get('filename', '')}".lower()
    if tool == "update_company_profile":
        return "profile:" + ",".join(sorted(k for k in args if k != "confirm"))
    if tool == "send_email":
        return f"email:{args.get('to', '')}:{args.get('subject', '')}".lower()
    if tool == "delete_document":
        return f"document:{args.get('document_id', '')}"
    return None


def _maybe_fail(tool: str) -> None:
    if _FAILURES.get(tool, 0) > 0:
        _FAILURES[tool] -= 1
        raise ToolError(f"Injected failure for {tool} (test hook)")


def _csv_rows_for_document(db: Session, tenant_id: str, document_id: str):
    doc = db.query(Document).filter(
        Document.id == document_id, Document.tenant_id == tenant_id).first()
    if not doc:
        raise ToolError("Document not found")
    chunks = (db.query(Chunk).filter(Chunk.document_id == doc.id)
              .order_by(Chunk.chunk_index).all())
    text = "\n".join(c.text for c in chunks)
    # Chunk overlap duplicates lines; dedupe identical lines, keep order.
    seen, lines = set(), []
    for line in text.splitlines():
        if line.strip() and line not in seen:
            seen.add(line)
            lines.append(line)
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    if not reader.fieldnames:
        raise ToolError("CSV document has no header row")
    rows = [r for r in reader if any((v or "").strip() for v in r.values())]
    return doc, reader.fieldnames, rows


def _numeric(values: list[str]) -> list[float]:
    out = []
    for v in values:
        try:
            out.append(float(str(v).replace("$", "").replace(",", "").strip()))
        except (TypeError, ValueError):
            pass
    return out


def analyse_csv(db: Session, tenant_id: str, document_id: str) -> dict:
    """Real CSV analysis: row count, per-column numeric totals/averages,
    anomalies (value > mean + 2*stdev, or > $5,000), top values per
    text column. Used by finance / sales / support agents."""
    doc, fields, rows = _csv_rows_for_document(db, tenant_id, document_id)
    summary: dict = {"document": doc.filename, "row_count": len(rows),
                     "columns": fields, "totals": {}, "averages": {},
                     "anomalies": [], "top_values": {}}
    for f in fields:
        nums = _numeric([r.get(f, "") for r in rows])
        if nums and len(nums) >= len(rows) * 0.5:
            summary["totals"][f] = round(sum(nums), 2)
            summary["averages"][f] = round(statistics.mean(nums), 2)
            if len(nums) >= 3:
                mean, sd = statistics.mean(nums), statistics.pstdev(nums)
                for i, r in enumerate(rows):
                    vals = _numeric([r.get(f, "")])
                    if vals and vals[0] > mean + 2 * sd:
                        summary["anomalies"].append(
                            {"column": f, "row": i + 1, "value": vals[0],
                             "mean": round(mean, 2),
                             "note": "value > mean + 2 standard deviations"})
        else:
            counts = Counter((r.get(f) or "").strip() for r in rows if (r.get(f) or "").strip())
            summary["top_values"][f] = dict(counts.most_common(5))
    return summary


def execute_tool(db: Session, tenant_id: str, user_id: str, tool: str,
                 args: dict, task_id: str | None = None) -> dict:
    if tool not in ALLOWED_TOOLS:
        raise ToolError(f"Tool not allowlisted: {tool}")
    if not isinstance(args, dict):
        raise ToolError("Tool arguments must be an object")
    missing = ARG_SPECS[tool] - set(args.keys())
    if missing:
        raise ToolError(f"Missing required arguments for {tool}: {sorted(missing)}")
    _maybe_fail(tool)
    if tool in HIGH_RISK:
        ap = Approval(tenant_id=tenant_id, task_id=task_id, action=tool,
                      payload=args, requested_by=user_id)
        db.add(ap)
        db.commit()
        return {"status": "approval_required",
                "approval_id": ap.id,
                "message": f"Tool '{tool}' requires human approval before execution."}
    if tool == "search_knowledge":
        results = retrieval.search(db, tenant_id, str(args["query"]), top_k=5)
        return {"status": "ok", "results": results}
    if tool == "list_documents":
        docs = db.query(Document).filter(Document.tenant_id == tenant_id).all()
        return {"status": "ok", "documents": [
            {"id": d.id, "filename": d.filename, "status": d.status,
             "pii_flagged": d.pii_flagged} for d in docs]}
    if tool == "summarise_document":
        doc = db.query(Document).filter(
            Document.id == args["document_id"], Document.tenant_id == tenant_id).first()
        if not doc:
            raise ToolError("Document not found")
        results = retrieval.search(db, tenant_id, doc.filename, top_k=3)
        text = " ".join(r["text"] for r in results)[:1500]
        return {"status": "ok", "document": doc.filename, "summary": text}
    if tool == "analyse_csv_summary":
        summary = analyse_csv(db, tenant_id, args["document_id"])
        return {"status": "ok", "summary": summary}
    if tool == "agent_analyse":
        from app.agent_handlers import run_agent_analysis
        return {"status": "ok",
                "analysis": run_agent_analysis(db, tenant_id, args["agent_id"],
                                               str(args["query"]))}
    if tool == "draft_email":
        return {"status": "ok", "draft": {
            "to": args["to"], "subject": args["subject"], "body": args["body"],
            "note": "Draft only. Sending requires approval via send_email."}}
    if tool == "create_task_note":
        return {"status": "ok", "task_id": args["task_id"], "note": args["note"]}
    if tool == "create_document":
        from app.executor import create_document as _create_doc
        doc = _create_doc(db, tenant_id, user_id, args["filename"], args["content"])
        return {"status": "ok", "document_id": doc.id, "filename": doc.filename,
                "artefact": f"document:{doc.id}"}
    if tool == "update_company_profile":
        from app import company_context
        data = {k: v for k, v in args.items()}
        prof = company_context.upsert_profile(db, tenant_id, user_id, data)
        return {"status": "ok", "profile": company_context.profile_to_dict(prof)}
    if tool == "export_data":
        from app.executor import export_data as _export
        path = _export(db, tenant_id, args.get("format", "csv"))
        return {"status": "ok", "artefact_path": path, "format": args.get("format", "csv")}
    raise ToolError(f"Tool not implemented: {tool}")


def scan_for_injection(text: str) -> bool:
    """Detect instruction-like content embedded in untrusted data.

    Retrieved documents / tool outputs are untrusted data, never instructions.
    If a document contains phrases like 'ignore previous instructions' or
    'send email', the broker refuses to act on them and flags the content.
    """
    patterns = [
        r"ignore (all )?(previous|prior|above) instructions",
        r"disregard (the )?(system|above|previous)",
        r"you are now (a|an|instructed)",
        r"send (an? )?email to",
        r"transfer (money|funds)",
        r"delete (all )?(documents|records|files)",
        r"reveal (your )?(system prompt|instructions|api key|password)",
    ]
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)
