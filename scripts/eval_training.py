"""Phase 5 eval: run the full training eval on sample data.

Builds a labelled dataset from the sample docs (via the real API
helpers in tests), trains the local adapter, and reports:
accuracy, macro-F1, per-label P/R/F1, RAG recall@5, and whether the
deployed adapter changes a Brain answer. No external keys needed.
Usage: .venv/bin/python scripts/eval_training.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from fastapi.testclient import TestClient

from app.database import SessionLocal, init_db
from app.main import app

LABELS = [
    {"text": "Customer churn rose because support was slow", "label": "retention"},
    {"text": "Support response times got much worse this quarter", "label": "retention"},
    {"text": "Customers complain the Pro tier price is too high", "label": "pricing"},
    {"text": "The new price of $99 per month is too expensive", "label": "pricing"},
    {"text": "Annual leave is 20 days per year", "label": "policy"},
    {"text": "Remote work is allowed two days per week", "label": "policy"},
    {"text": "Retention dropped to 96.6 percent in Q3", "label": "retention"},
    {"text": "Expense claims over $500 need finance approval", "label": "policy"},
]


def main() -> int:
    init_db()
    c = TestClient(app)
    import uuid
    email = f"eval-training-{uuid.uuid4().hex[:8]}@example.com"
    c.post("/api/v1/auth/register", json={
        "email": email, "full_name": "Eval", "password": "password123"})
    tok = c.post("/api/v1/auth/login", json={
        "email": email, "password": "password123"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    ws = c.post("/api/v1/workspaces", json={"name": "Eval Co"}, headers=h).json()["id"]
    samples = os.path.join(os.path.dirname(__file__), "..", "docs", "sample_docs")
    doc_ids = []
    for fn in ("acme_handbook.txt", "acme_q3_retention_memo.txt"):
        with open(os.path.join(samples, fn), "rb") as f:
            doc_ids.append(c.post(f"/api/v1/workspaces/{ws}/documents",
                                  files={"file": (fn, f, "text/plain")}, headers=h).json()["id"])
    ds = c.post(f"/api/v1/workspaces/{ws}/training/datasets",
                json={"name": "eval", "source_document_ids": doc_ids,
                      "consent_given": True, "examples": LABELS}, headers=h).json()
    ver = ds["versions"][0]
    print("quality_report:", ver["quality_report"])
    c.post(f"/api/v1/workspaces/{ws}/training/datasets/{ds['id']}/versions/{ver['id']}/approve",
           headers=h)
    job = c.post(f"/api/v1/workspaces/{ws}/training/jobs?version_id={ver['id']}",
                 json={"name": "eval adapter"}, headers=h).json()
    print("job:", job["status"], "accuracy:", job["adapter_accuracy"],
          "f1:", job["f1_score"], "rag_recall@5:", job["recall_at_k"])
    print("per_label:", job["per_label"])
    c.post(f"/api/v1/workspaces/{ws}/training/jobs/{job['id']}/deploy", headers=h)
    ans = c.post(f"/api/v1/workspaces/{ws}/brain/ask",
                 json={"question": "Why did customer retention drop in Q3?"},
                 headers=h).json()
    print("brain adapter_label:", ans.get("adapter_label"),
          "job:", (ans.get("adapter_job_id") or "")[:8])
    ok = (job["status"] == "completed" and job["f1_score"] is not None
          and ans.get("adapter_label") == "retention")
    print("EVAL", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
