"""Phase 5 — Company AI Training (full): quality/schema, F1 + RAG eval,
deploy approval gate, A/B, drift, Brain adapter effect, rollback,
export+delete removes artefacts, consent gate, cross-tenant denial,
retention purge, HF LoRA honest failure."""
import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload
from test_training import LABELS

LABELS_B = [
    {"text": "Customers love the new pricing", "label": "pricing"},
    {"text": "Pricing is now fair and clear", "label": "pricing"},
    {"text": "The price cut helped sales", "label": "pricing"},
    {"text": "The new price is great value", "label": "pricing"},
    {"text": "Pricing plans are much better now", "label": "pricing"},
    {"text": "Customers praise the pricing", "label": "pricing"},
    {"text": "The price is right for everyone", "label": "pricing"},
    {"text": "Churn is rising again", "label": "retention"},
]


def _setup(client, consent=True, extra_docs=()):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    doc_ids = []
    for fn in ("acme_handbook.txt", "acme_q3_retention_memo.txt", *extra_docs):
        doc_ids.append(upload(client, u["access_token"], ws["id"],
                              os.path.join(SAMPLES, fn))["id"])
    return u, ws, doc_ids


def _make_dataset(client, u, ws, doc_ids, labels=LABELS, name="D", consent=True,
                  pii_redact=False, retention=None):
    body = {"name": name, "source_document_ids": doc_ids,
            "consent_given": consent, "examples": labels,
            "pii_redact": pii_redact}
    if retention is not None:
        body["retention_days"] = retention
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/datasets",
                    json=body, headers=auth_headers(u["access_token"]))
    assert r.status_code == 201, r.text
    return r.json()


def _approve(client, u, ws, ds):
    ver_id = ds["versions"][0]["id"]
    r = client.post(
        f"/api/v1/workspaces/{ws['id']}/training/datasets/{ds['id']}/versions/{ver_id}/approve",
        headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    return ver_id


def _train(client, u, ws, ver_id, name="adapter v1", job_type="local_adapter"):
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs?version_id={ver_id}",
                    json={"name": name, "job_type": job_type},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201, r.text
    return r.json()


def test_quality_report_and_schema_detection(client):
    u, ws, doc_ids = _setup(client, extra_docs=("acme_invoices.csv",))
    ds = _make_dataset(client, u, ws, doc_ids)
    v = ds["versions"][0]
    qr = v["quality_report"]
    assert qr["total_examples"] >= len(LABELS)
    assert qr["label_distribution"] == {"retention": 3, "pricing": 2, "policy": 3}
    assert qr["labelled"] == len(LABELS)
    # Schema detection: invoices.csv header columns.
    assert "invoice_id" in v["schema"].get("columns", {}), v["schema"]
    assert v["schema"]["columns"]["amount"] == "number"


def test_pii_redaction(client):
    u, ws, doc_ids = _setup(client)
    labels = LABELS + [{"text": "Email jane@example.com about the bill",
                        "label": "pricing"}]
    ds = _make_dataset(client, u, ws, doc_ids, labels=labels, pii_redact=True)
    v = ds["versions"][0]
    assert v["quality_report"]["pii_redacted_count"] >= 1
    assert v["quality_report"]["pii_flagged"] is True
    # Redacted text must not contain the raw email in any example.
    from app.database import SessionLocal
    from app.models import DatasetVersion
    db = SessionLocal()
    try:
        ver = db.query(DatasetVersion).filter(DatasetVersion.id == v["id"]).first()
        assert all("jane@example.com" not in e["text"] for e in ver.examples)
        assert any("[REDACTED email]" in e["text"] for e in ver.examples)
    finally:
        db.close()


def test_eval_metrics_f1_per_label_and_rag_recall(client):
    u, ws, doc_ids = _setup(client)
    ds = _make_dataset(client, u, ws, doc_ids)
    ver_id = _approve(client, u, ws, ds)
    job = _train(client, u, ws, ver_id)
    assert job["status"] == "completed", job
    assert job["f1_score"] is not None and 0.0 <= job["f1_score"] <= 1.0
    assert set(job["per_label"]) == {"retention", "pricing", "policy"}
    for lab, m in job["per_label"].items():
        assert 0.0 <= m["precision"] <= 1.0 and 0.0 <= m["recall"] <= 1.0
    assert job["recall_at_k"]["evaluated"] >= 0
    assert job["progress"] == 1.0
    assert len(job["logs"]) >= 3
    # MLflow-style run recorded.
    r = client.get(f"/api/v1/workspaces/{ws['id']}/training/jobs/{job['id']}/runs",
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200 and len(r.json()) == 1
    assert r.json()[0]["metrics"]["f1_macro"] == job["f1_score"]


def test_deploy_approval_gate(client):
    u, ws, doc_ids = _setup(client)
    ds = _make_dataset(client, u, ws, doc_ids)
    ver_id = _approve(client, u, ws, ds)
    job = _train(client, u, ws, ver_id)
    # Request approval -> deploy blocked until approved.
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs/{job['id']}/request-deploy",
                    headers=auth_headers(u["access_token"]))
    assert r.json()["deployment_status"] == "pending_approval"
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs/{job['id']}/deploy",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 400
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs/{job['id']}/approve-deploy",
                    headers=auth_headers(u["access_token"]))
    assert r.json()["deployment_status"] == "approved"
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs/{job['id']}/deploy",
                    headers=auth_headers(u["access_token"]))
    assert r.json()["status"] == "deployed"


def test_deployed_adapter_changes_brain_answer(client):
    u, ws, doc_ids = _setup(client)
    ds = _make_dataset(client, u, ws, doc_ids)
    ver_id = _approve(client, u, ws, ds)
    job = _train(client, u, ws, ver_id)
    client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs/{job['id']}/deploy",
                headers=auth_headers(u["access_token"]))
    r = client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": "Why did customer retention drop in Q3?"},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["adapter_label"] == "retention", body
    assert body["adapter_job_id"] == job["id"]
    assert "Company AI classification: retention" in body["answer"]


def test_ab_test_routing_and_completion(client):
    u, ws, doc_ids = _setup(client)
    ds1 = _make_dataset(client, u, ws, doc_ids, name="A")
    v1 = _approve(client, u, ws, ds1)
    job_a = _train(client, u, ws, v1, name="adapter A")
    ds2 = _make_dataset(client, u, ws, doc_ids, labels=LABELS_B, name="B")
    v2 = _approve(client, u, ws, ds2)
    job_b = _train(client, u, ws, v2, name="adapter B")
    assert job_a["status"] == "completed" and job_b["status"] == "completed"
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/ab-tests",
                    json={"job_a_id": job_a["id"], "job_b_id": job_b["id"],
                          "traffic_split_b": 0.5},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201, r.text
    ab = r.json()
    # Ask several questions: assignments are recorded and deterministic.
    for q in ("Why did customer retention drop?", "What is the pricing?",
              "How much leave do we get?", "Is churn rising?"):
        client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": q}, headers=auth_headers(u["access_token"]))
    r = client.get(f"/api/v1/workspaces/{ws['id']}/training/ab-tests",
                   headers=auth_headers(u["access_token"]))
    metrics = r.json()[0]["metrics"]
    assert sum(metrics.values()) == 4, metrics
    # Complete with B as winner: B deploys, A (if deployed) rolls back.
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/ab-tests/{ab['id']}/complete",
                    json={"winner_job_id": job_b["id"]},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "completed"
    assert r.json()["winner_job_id"] == job_b["id"]
    jobs = client.get(f"/api/v1/workspaces/{ws['id']}/training/jobs",
                      headers=auth_headers(u["access_token"])).json()
    by_id = {j["id"]: j for j in jobs}
    assert by_id[job_b["id"]]["status"] == "deployed"


def test_drift_alert_on_label_shift(client):
    u, ws, doc_ids = _setup(client)
    ds = _make_dataset(client, u, ws, doc_ids, name="D")
    # Second version of the SAME dataset with a heavily shifted mix:
    # build it by creating another dataset is not the same id, so use the
    # internal build_version directly on the same dataset.
    from app.database import SessionLocal
    from app import training as tr
    from app.models import Dataset as DS
    db = SessionLocal()
    try:
        d = db.query(DS).filter(DS.id == ds["id"]).first()
        tr.build_version(db, ws["id"], d, examples=LABELS_B)
        db.commit()
    finally:
        db.close()
    r = client.post(f"/api/v1/workspaces/{ws['id']}/training/datasets/{ds['id']}/check-drift",
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    assert len(r.json()) >= 1, r.json()
    assert r.json()[0]["metric"] == "label_distribution"
    assert r.json()[0]["delta"] > 0.30


def test_rollback_restores_previous_version(client):
    u, ws, doc_ids = _setup(client)
    ds = _make_dataset(client, u, ws, doc_ids)
    ver_id = _approve(client, u, ws, ds)
    job = _train(client, u, ws, ver_id)
    client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs/{job['id']}/deploy",
                headers=auth_headers(u["access_token"]))
    r = client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": "Why did customer retention drop?"},
                    headers=auth_headers(u["access_token"]))
    assert r.json()["adapter_label"] == "retention"
    client.post(f"/api/v1/workspaces/{ws['id']}/training/jobs/{job['id']}/rollback",
                headers=auth_headers(u["access_token"]))
    r = client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": "Why did customer retention drop?"},
                    headers=auth_headers(u["access_token"]))
    assert r.json()["adapter_label"] is None, r.json()


def test_delete_removes_artefacts(client):
    u, ws, doc_ids = _setup(client)
    ds = _make_dataset(client, u, ws, doc_ids)
    ver_id = _approve(client, u, ws, ds)
    job = _train(client, u, ws, ver_id)
    assert os.path.exists(job["artefact_path"])
    r = client.delete(f"/api/v1/workspaces/{ws['id']}/training/datasets/{ds['id']}",
                      headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    assert r.json()["artefact_files_removed"] >= 1
    assert r.json()["jobs_removed"] >= 1
    assert not os.path.exists(job["artefact_path"])


def test_consent_blocks_cloud_and_hf_jobs(client):
    u, ws, doc_ids = _setup(client)
    ds = _make_dataset(client, u, ws, doc_ids, consent=False)
    ver_id = _approve(client, u, ws, ds)
    for jt in ("cloud_finetune", "hf_lora"):
        job = _train(client, u, ws, ver_id, name=jt, job_type=jt)
        assert job["status"] == "failed", job
        assert "consent" in job["error"].lower(), job


def test_cloud_job_cost_estimate_and_honest_failure(client):
    u, ws, doc_ids = _setup(client)
    ds = _make_dataset(client, u, ws, doc_ids, consent=True)
    ver_id = _approve(client, u, ws, ds)
    job = _train(client, u, ws, ver_id, name="cloud", job_type="cloud_finetune")
    assert job["status"] == "failed", job
    assert job["cloud_cost_estimate"] is not None
    assert job["cloud_cost_estimate"] >= 0
    assert "cloud" in job["error"].lower()


def test_hf_lora_fails_honestly_without_gpu_libs(client):
    u, ws, doc_ids = _setup(client)
    ds = _make_dataset(client, u, ws, doc_ids, consent=True)
    ver_id = _approve(client, u, ws, ds)
    job = _train(client, u, ws, ver_id, name="lora", job_type="hf_lora")
    assert job["status"] == "failed", job
    assert "torch" in job["error"].lower() or "peft" in job["error"].lower()


def test_training_cross_tenant_denial(client):
    u, ws, doc_ids = _setup(client)
    other = make_user(client, "other2@example.com")
    ds = _make_dataset(client, u, ws, doc_ids)
    r = client.post(
        f"/api/v1/workspaces/{ws['id']}/training/datasets/{ds['id']}/check-drift",
        headers=auth_headers(other["access_token"]))
    assert r.status_code in (403, 404)
    r = client.get(f"/api/v1/workspaces/{ws['id']}/training/drift-alerts",
                   headers=auth_headers(other["access_token"]))
    assert r.status_code in (403, 404)


def test_retention_purge(client):
    from app.database import SessionLocal
    from app.models import Dataset as DS
    from app import training as tr

    u, ws, doc_ids = _setup(client)
    ds = _make_dataset(client, u, ws, doc_ids, retention=1)
    db = SessionLocal()
    try:
        from datetime import datetime, timedelta, timezone
        d = db.query(DS).filter(DS.id == ds["id"]).first()
        d.created_at = datetime.now(timezone.utc) - timedelta(days=5)
        db.commit()
        deleted = tr.purge_expired_datasets(db)
    finally:
        db.close()
    assert ds["id"] in deleted
    r = client.get(f"/api/v1/workspaces/{ws['id']}/training/datasets",
                   headers=auth_headers(u["access_token"]))
    assert r.json() == []
