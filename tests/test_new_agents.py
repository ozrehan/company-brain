import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload

CSVS = ("acme_invoices.csv", "acme_sales_pipeline.csv", "acme_support_tickets.csv")


def _setup(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    for fn in ("acme_handbook.txt", "acme_q3_retention_memo.txt") + CSVS:
        upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, fn))
    return u, ws


def _run_task(client, ws_id, token, objective):
    r = client.post(f"/api/v1/workspaces/{ws_id}/tasks",
                    json={"objective": objective}, headers=auth_headers(token))
    assert r.status_code == 201, r.text
    return r.json()


def test_ten_agents_implemented(client):
    from app import agents as reg
    impl = [a for a in reg.list_agents() if a["status"] == "implemented"]
    assert len(impl) >= 10, [a["id"] for a in impl]
    ids = {a["id"] for a in impl}
    assert {"finance", "hr", "sales", "marketing", "support",
            "project_mgmt"} <= ids


def test_finance_agent_analyses_invoices(client):
    u, ws = _setup(client)
    body = _run_task(client, ws["id"], u["access_token"],
                     "Finance: analyse invoices and expenses for Q3")
    assert body["status"] == "completed", body
    assert body["steps"][0]["agent_id"] == "finance"
    assert "finance" in body["result"].lower()
    # Real totals: invoice amounts sum to 16240.
    assert "16240" in body["result"]


def test_sales_agent_pipeline(client):
    u, ws = _setup(client)
    body = _run_task(client, ws["id"], u["access_token"],
                     "Sales: analyse the sales pipeline and top customers")
    assert body["status"] == "completed", body
    assert body["steps"][0]["agent_id"] == "sales"


def test_support_agent_triages_tickets(client):
    u, ws = _setup(client)
    body = _run_task(client, ws["id"], u["access_token"],
                     "Support: triage the support tickets")
    assert body["status"] == "completed", body
    assert body["steps"][0]["agent_id"] == "support"
    assert "high_priority_drafts" in body["result"] or "support" in body["result"].lower()


def test_hr_agent_answers_from_handbook(client):
    u, ws = _setup(client)
    body = _run_task(client, ws["id"], u["access_token"],
                     "HR: what is the annual leave policy?")
    assert body["status"] == "completed", body
    assert body["steps"][0]["agent_id"] == "hr"
    assert "20" in body["result"]  # 20 days annual leave, from the handbook


def test_marketing_and_project_agents(client):
    u, ws = _setup(client)
    m = _run_task(client, ws["id"], u["access_token"],
                  "Marketing: draft a campaign for Acme CRM")
    assert m["status"] == "completed" and m["steps"][0]["agent_id"] == "marketing"
    p = _run_task(client, ws["id"], u["access_token"],
                  "Project: what are the milestones and blockers?")
    assert p["status"] == "completed" and p["steps"][0]["agent_id"] == "project_mgmt"


def test_csv_analysis_tool_is_real(client):
    from app.database import SessionLocal
    from app import tools
    u, ws = _setup(client)
    docs = client.get(f"/api/v1/workspaces/{ws['id']}/documents",
                      headers=auth_headers(u["access_token"])).json()
    inv = next(d for d in docs if d["filename"] == "acme_invoices.csv")
    db = SessionLocal()
    try:
        s = tools.analyse_csv(db, ws["id"], inv["id"])
    finally:
        db.close()
    assert s["row_count"] == 8
    assert s["totals"]["amount"] == 16240.0  # 1200+850+4990+1100+750+5200+900+1250
    assert s["top_values"]["customer"]["Acme Retail"] == 3
