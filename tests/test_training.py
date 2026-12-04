import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload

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


def _setup(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    d1 = upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    d2 = upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    return u, ws, [d1["id"], d2["id"]]


def test_dataset_version_requires_approval_before_training(client):
    u, ws, doc_ids = _setup(client)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/datasets",
                    json={"name": "Acme labelled", "source_document_ids": doc_ids,
                          "consent_given": True, "examples": LABELS},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201, r.text
    ds = r.json()
    assert ds["versions"][0]["status"] == "awaiting_approval"
    assert ds["versions"][0]["example_count"] >= len(LABELS)
    ver_id = ds["versions"][0]["id"]
    # Training before approval must fail honestly.
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs?version_id={ver_id}",
                    json={"name": "adapter v1"}, headers=auth_headers(u["access_token"]))
    assert r.status_code == 201
    assert r.json()["status"] == "failed"
    assert "approved" in r.json()["error"]


def test_full_training_flow_with_eval_and_rollback(client):
    u, ws, doc_ids = _setup(client)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/datasets",
                    json={"name": "Acme labelled", "source_document_ids": doc_ids,
                          "consent_given": True, "examples": LABELS},
                    headers=auth_headers(u["access_token"]))
    ds = r.json()
    ver_id = ds["versions"][0]["id"]
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/datasets/{ds['id']}/versions/{ver_id}/approve",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs?version_id={ver_id}",
                    json={"name": "adapter v1"}, headers=auth_headers(u["access_token"]))
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["status"] == "completed", job
    assert job["adapter_accuracy"] is not None
    assert job["baseline_accuracy"] is not None
    assert job["eval_report"]["test_size"] > 0
    assert job["artefact_path"] and os.path.exists(job["artefact_path"])
    # Deploy, then rollback.
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs/{job['id']}/deploy",
                    headers=auth_headers(u["access_token"]))
    assert r.json()["status"] == "deployed"
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs/{job['id']}/rollback",
                    headers=auth_headers(u["access_token"]))
    assert r.json()["status"] == "rolled_back"


def test_cloud_finetune_fails_honestly_without_cloud(client):
    u, ws, doc_ids = _setup(client)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/datasets",
                    json={"name": "D", "source_document_ids": doc_ids, "examples": LABELS},
                    headers=auth_headers(u["access_token"]))
    ver_id = r.json()["versions"][0]["id"]
    client.post(f"/api/v1/workspaces/{ws['id']}/training/datasets/{r.json()['id']}/versions/{ver_id}/approve",
                headers=auth_headers(u["access_token"]))
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs?version_id={ver_id}",
                    json={"name": "ergo attempt", "job_type": "cloud_finetune"},
                    headers=auth_headers(u["access_token"]))
    assert r.json()["status"] == "failed"
    assert "cloud" in r.json()["error"].lower()


def test_dataset_export_and_delete(client):
    u, ws, doc_ids = _setup(client)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/datasets",
                    json={"name": "D", "source_document_ids": doc_ids, "examples": LABELS},
                    headers=auth_headers(u["access_token"]))
    ds = r.json()
    r = client.get(f"/api/v1/workspaces/{ws['id']}/training/datasets/{ds['id']}/export",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert len(r.json()["versions"][0]["examples"]) >= len(LABELS)
    r = client.delete(f"/api/v1/workspaces/{ws['id']}/training/datasets/{ds['id']}",
                      headers=auth_headers(u["access_token"]))
    assert r.status_code == 200
    assert client.get(f"/api/v1/workspaces/{ws['id']}/training/datasets",
                      headers=auth_headers(u["access_token"])).json() == []


def test_training_tenant_isolation(client):
    u, ws, doc_ids = _setup(client)
    other = make_user(client, "other@example.com")
    r = client.get(f"/api/v1/workspaces/{ws['id']}/training/datasets",
                   headers=auth_headers(other["access_token"]))
    assert r.status_code in (403, 404)
