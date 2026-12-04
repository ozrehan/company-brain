import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def test_task_plan_and_execute(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    r = client.post(f"/api/v1/workspaces/{ws['id']}/tasks",
                    json={"objective": "Find out why customer retention dropped this month"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "completed"
    assert len(body["plan"]) >= 1
    assert all(s["status"] == "done" for s in body["steps"])
    assert body["result"] and "retention" in body["result"].lower()


def test_task_idempotent_resubmit(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    payload = {"objective": "Summarise the handbook", "idempotency_key": "key-123"}
    r1 = client.post(f"/api/v1/workspaces/{ws['id']}/tasks", json=payload,
                     headers=auth_headers(u["access_token"]))
    r2 = client.post(f"/api/v1/workspaces/{ws['id']}/tasks", json=payload,
                     headers=auth_headers(u["access_token"]))
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]


def test_plan_never_routes_to_planned_agent(client):
    from app.orchestrator import plan_task
    from app import agents as reg
    for objective in ["Find out why retention dropped", "Summarise the handbook",
                      "Analyse the csv data", "Hello"]:
        for step in plan_task(objective):
            assert reg.get_agent(step["agent_id"]).status == "implemented"
