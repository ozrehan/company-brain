"""Router evaluation harness (Phase 2) — run from the repo root:

    cd backend && .venv/bin/python ../scripts/e2e_acceptance.py  # also runs it
    .venv/bin/python ../scripts/eval_router.py

Runs the same small task set (classification, extraction, analysis, code,
sensitive) against each available provider, records accuracy / latency /
estimated cost in the DB (eval_runs + router_decisions), and prints a table.
Accuracy here means: the router picked the expected provider for this
machine's configuration AND the completion succeeded. It is our own
evaluation — never a public benchmark score.
"""
import os
import sys
import tempfile

os.environ.setdefault("DATABASE_URL",
                      "sqlite:///" + os.path.join(tempfile.gettempdir(), "cb_eval.db"))
os.environ.setdefault("JWT_SECRET", "eval-secret")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.database import Base, SessionLocal, engine, init_db
from app.router import run_router_eval


def main():
    Base.metadata.drop_all(bind=engine)
    init_db()
    db = SessionLocal()
    try:
        results = run_router_eval(db, tenant_id=None)
    finally:
        db.close()
    print(f"{'task':<16}{'provider':<10}{'model':<24}{'acc':<6}{'latency':<9}{'cost':<8}status")
    for r in results:
        print(f"{r['task_type']:<16}{r['provider']:<10}{r['model']:<24}"
              f"{r['accuracy']:<6}{r['latency_ms']:<9}{r['est_cost']:<8}{r['status']}")
    mean_acc = sum(r["accuracy"] for r in results) / len(results) if results else 0
    print(f"\nMean accuracy: {mean_acc:.2f} over {len(results)} tasks "
          f"(expected provider + successful completion, no external keys).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
