"""Training Centre pipeline — Phase 5 (full).

Technique split, honest:
- RAG + knowledge graph: changing factual knowledge (already live).
- Local adapter: a small tenant-specific TF-IDF + logistic-regression
  classifier trained on company-labelled examples. REAL small model,
  trained locally — NOT a fine-tune of a trillion-parameter model.
- HF LoRA (transformers + peft): ATTEMPTED 2026-12-05. A pip dry-run
  resolved cleanly (transformers 5.26.0, peft 0.22.0) but pulls
  torch 2.15.0 plus ~30 nvidia CUDA packages — several GB, and there is
  no GPU on this VM. So HF LoRA is a *defined, costed* job type that
  stays failed/queued here and is marked requires-GPU/infra; it is never
  faked as a completed training run. Full fine-tuning of large models
  (e.g. Amazon Ergo-class) requires cloud GPUs / Bedrock custom training.
- Every step is gated: dataset version -> customer approval -> job ->
  evaluation (accuracy + macro-F1 + per-label + RAG recall@k) ->
  deployment approval -> deploy / A-B -> monitoring (drift) -> rollback.
- No customer data is used for shared models without explicit opt-in:
  consent_given defaults False and is enforced in code (see
  routers/training.py) and tested.
"""
import hashlib
import json
import os
import pickle
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app import ingestion
from app.config import settings
from app.models import (
    ABTest, Chunk, ChunkEmbedding, Dataset, DatasetVersion, Document,
    DriftAlert, TrainingJob, TrainingRun,
)

ARTEFACT_DIR = os.path.join(settings.UPLOAD_DIR, "artefacts")

# Rough cloud fine-tune pricing used ONLY for the cost estimate shown to
# the customer before any job is submitted (USD per 1M training tokens).
# Anthropic has no general fine-tuning API — it is not a valid cloud
# provider here and create_cloud_job fails it honestly.
CLOUD_FINETUNE_PRICE_PER_1M = {"bedrock": 25.0, "openai": 8.0, "gemini": 10.0}


def as_hf_dataset(examples: list[dict]):
    """Return the examples as a Hugging Face `datasets.Dataset`
    (Arrow-backed, Apache-2.0) when the library is installed, else None.
    Used for deterministic eval-set handling; the adapter itself trains
    on the same rows via scikit-learn."""
    try:
        from datasets import Dataset as HFDataset
    except ImportError:
        return None
    rows = [{"text": str(e.get("text", "")), "label": str(e.get("label", "")),
             "source_document": str(e.get("source_document", ""))}
            for e in examples]
    return HFDataset.from_list(rows)


def redact_pii(text: str) -> tuple[str, int]:
    """Replace PII with placeholders. Returns (redacted_text, count)."""
    count = 0
    out = text
    for name, pat in ingestion.PII_PATTERNS.items():
        found = pat.findall(out)
        if found:
            count += len(found)
            out = pat.sub(f"[REDACTED {name}]", out)
    return out, count


def detect_schema(db: Session, tenant_id: str, dataset: Dataset) -> dict:
    """Schema detection for tabular source documents (.csv/.xlsx).

    Reads the first non-empty line of each tabular document's chunks and
    infers column names + a type guess per column from a sample of values.
    Non-tabular documents yield an empty schema — that is a real result,
    not an error.
    """
    columns: dict[str, str] = {}
    for doc_id in (dataset.source_document_ids or []):
        doc = db.query(Document).filter(
            Document.id == doc_id, Document.tenant_id == tenant_id).first()
        if not doc or not doc.filename.lower().endswith((".csv", ".xlsx")):
            continue
        chunks = db.query(Chunk).filter(Chunk.document_id == doc.id).order_by(
            Chunk.chunk_index).limit(3).all()
        if not chunks:
            continue
        first = chunks[0].text.strip().splitlines()
        if not first:
            continue
        header = first[0]
        sep = " | " if " | " in header else ("," if "," in header else None)
        if not sep:
            continue
        names = [h.strip() for h in header.split(sep) if h.strip()]
        # Sample values from the following lines to guess types.
        samples: dict[str, list[str]] = {n: [] for n in names}
        for line in first[1:6]:
            vals = [v.strip() for v in line.split(sep)]
            for n, v in zip(names, vals):
                if v:
                    samples[n].append(v)
        for n in names:
            vals = samples.get(n, [])
            if vals and all(re.fullmatch(r"-?\d+(\.\d+)?", v.replace(",", "")) for v in vals):
                columns[n] = "number"
            elif vals and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", v) for v in vals):
                columns[n] = "date"
            else:
                columns[n] = "text"
    return {"columns": columns, "source": "tabular-documents" if columns else "none"}


def compute_quality_report(built: list[dict], dedup_removed: int,
                           pii_types: set, redacted: int,
                           schema: dict) -> dict:
    labels = [e["label"] for e in built if e.get("label")]
    dist = dict(Counter(labels))
    lengths = [len(e["text"]) for e in built]
    return {
        "total_examples": len(built),
        "labelled": len(labels),
        "unlabelled": len(built) - len(labels),
        "label_distribution": dist,
        "labels": sorted(dist),
        "dedup_removed": dedup_removed,
        "pii_flagged": bool(pii_types),
        "pii_types": sorted(pii_types),
        "pii_redacted_count": redacted,
        "empty_removed": 0,
        "avg_text_chars": round(sum(lengths) / len(lengths), 1) if lengths else 0,
        "schema_columns": len(schema.get("columns", {})),
    }


def build_version(db: Session, tenant_id: str, dataset: Dataset,
                  examples: list[dict] | None = None) -> DatasetVersion:
    """Clean + dedup + PII-flag (and optionally redact) examples drawn
    from the dataset's documents."""
    docs = db.query(Document).filter(
        Document.tenant_id == tenant_id,
        Document.id.in_(dataset.source_document_ids or [])).all()
    seen: set[str] = set()
    built: list[dict] = []
    removed = 0
    redacted = 0
    pii_types: set[str] = set()
    for doc in docs:
        for chunk in db.query(Chunk).filter(Chunk.document_id == doc.id).all():
            text = chunk.text.strip()
            if not text or text in seen:
                removed += 1
                continue
            seen.add(text)
            from app.ingestion import PII_PATTERNS
            found = {n for n, p in PII_PATTERNS.items() if p.search(text)}
            pii_types |= found
            if dataset.pii_redact and found:
                text, n = redact_pii(text)
                redacted += n
            built.append({"text": text, "label": None, "source_document": doc.filename})
    for ex in (examples or []):
        t = str(ex.get("text", "")).strip()
        if not t or t in seen:
            removed += 1
            continue
        seen.add(t)
        if dataset.pii_redact:
            t, n = redact_pii(t)
            redacted += n
            if n:
                pii_types |= {nm for nm, p in ingestion.PII_PATTERNS.items()
                              if p.search(str(ex.get("text", "")))}
        built.append({"text": t, "label": ex.get("label"), "source_document": "labelled"})
    schema = detect_schema(db, tenant_id, dataset)
    report = compute_quality_report(built, removed, pii_types, redacted, schema)
    version_no = (db.query(DatasetVersion).filter(
        DatasetVersion.dataset_id == dataset.id).count() + 1)
    ver = DatasetVersion(tenant_id=tenant_id, dataset_id=dataset.id,
                         version=version_no, status="awaiting_approval",
                         example_count=len(built), dedup_removed=removed,
                         pii_flagged=bool(pii_types), pii_types=sorted(pii_types),
                         examples=built, quality_report=report, schema=schema)
    db.add(ver)
    db.commit()
    return ver


def _log(job: TrainingJob, step: str, detail: str = "") -> None:
    logs = list(job.logs or [])
    logs.append({"step": step, "detail": detail})
    job.logs = logs


def evaluate_rag(db: Session, tenant_id: str, pairs: list[dict], k: int = 5) -> dict:
    """RAG recall@k: for each (query, expected_document_id) pair, is the
    expected document among the top-k retrieved chunks? Real retrieval,
    real measurement — no canned scores."""
    from app import retrieval

    if not pairs:
        return {"k": k, "recall": None, "evaluated": 0, "hits": 0}
    hits = 0
    per_query = []
    for p in pairs:
        results = retrieval.search(db, tenant_id, p["query"], top_k=k)
        hit = any(r["document_id"] == p["expected_document_id"] for r in results)
        hits += 1 if hit else 0
        per_query.append({"query": p["query"][:80], "hit": hit})
    return {"k": k, "recall": round(hits / len(pairs), 4) if pairs else None,
            "evaluated": len(pairs), "hits": hits, "per_query": per_query}


def run_adapter_job(db: Session, job: TrainingJob) -> TrainingJob:
    """Train the small local adapter with progress + logs, held-out eval
    (accuracy, macro-F1, per-label P/R/F1) and RAG recall@k, and record an
    MLflow-style TrainingRun row (params + metrics, no MLflow server)."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, classification_report, f1_score
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import Pipeline

    ver = db.query(DatasetVersion).filter(
        DatasetVersion.id == job.dataset_version_id).first()
    if not ver or ver.status != "approved":
        job.status = "failed"
        job.error = "Dataset version must be customer-approved before training"
        _log(job, "gate", "version not approved")
        db.commit()
        return job
    labelled = [e for e in (ver.examples or []) if e.get("label")]
    if len(labelled) < 4 or len({e["label"] for e in labelled}) < 2:
        job.status = "failed"
        job.error = ("Local adapter training needs at least 4 labelled examples "
                     "across at least 2 labels. Add labels to the dataset version.")
        _log(job, "gate", "too few labelled examples")
        db.commit()
        return job
    job.status = "running"
    job.progress = 0.05
    _log(job, "start", f"{len(labelled)} labelled examples, {len(set(e['label'] for e in labelled))} labels")
    hf_ds = as_hf_dataset(labelled)
    if hf_ds is not None:
        _log(job, "hf_dataset", f"HF datasets.Dataset built: {len(hf_ds)} rows, "
                                f"features={list(hf_ds.features)}")
    db.commit()
    try:
        texts = [e["text"] for e in labelled]
        labels = [e["label"] for e in labelled]
        # Stratified split when every label has >=2 examples, else plain split.
        # The test set must hold at least one example per class (sklearn
        # requires test_size >= n_classes for a stratified split).
        counts = Counter(labels)
        n_classes = len(counts)
        strat = labels if min(counts.values()) >= 2 else None
        if strat is not None:
            n_test = max(int(len(texts) * 0.25), n_classes)
            n_test = min(n_test, len(texts) - n_classes)  # keep >=1/class in train too
            X_train, X_test, y_train, y_test = train_test_split(
                texts, labels, test_size=n_test, random_state=42, stratify=strat)
        else:
            X_train, X_test, y_train, y_test = train_test_split(
                texts, labels, test_size=0.25, random_state=42)
        job.progress = 0.3
        _log(job, "split", f"train={len(X_train)} test={len(X_test)}")
        db.commit()
        majority = Counter(y_train).most_common(1)[0][0]
        baseline = accuracy_score(y_test, [majority] * len(y_test))
        pipe = Pipeline([("tfidf", TfidfVectorizer(stop_words="english", max_features=2000)),
                         ("clf", LogisticRegression(max_iter=1000))])
        pipe.fit(X_train, y_train)
        job.progress = 0.7
        _log(job, "fit", "TF-IDF + logistic regression fitted")
        db.commit()
        preds = pipe.predict(X_test)
        acc = accuracy_score(y_test, preds)
        f1 = f1_score(y_test, preds, average="macro", zero_division=0)
        report = classification_report(y_test, preds, output_dict=True, zero_division=0)
        per_label = {k: {"precision": round(v["precision"], 4),
                         "recall": round(v["recall"], 4),
                         "f1": round(v["f1-score"], 4)}
                     for k, v in report.items()
                     if isinstance(v, dict) and "precision" in v
                     and k not in ("macro avg", "weighted avg", "accuracy")}
        # RAG recall@k on the held-out examples: can retrieval find the
        # chunk each test example came from?
        pairs = []
        for e in labelled:
            # Only examples drawn from documents have a retrievable source.
            src = e.get("source_document")
            if src and src != "labelled":
                doc = db.query(Document).filter(
                    Document.tenant_id == job.tenant_id,
                    Document.filename == src).first()
                if doc:
                    pairs.append({"query": e["text"][:200],
                                  "expected_document_id": doc.id})
        rag = evaluate_rag(db, job.tenant_id, pairs[:8], k=5) if pairs else {
            "k": 5, "recall": None, "evaluated": 0, "hits": 0,
            "note": "no document-sourced examples to evaluate RAG on"}
        job.progress = 0.9
        _log(job, "eval", f"accuracy={acc:.3f} f1={f1:.3f} rag_recall@5={rag.get('recall')}")
        db.commit()
        os.makedirs(os.path.join(ARTEFACT_DIR, job.tenant_id), exist_ok=True)
        path = os.path.join(ARTEFACT_DIR, job.tenant_id, f"{job.id}.pkl")
        with open(path, "wb") as f:
            pickle.dump({"model": pipe, "labels": sorted(set(labels)),
                         "dataset_version_id": ver.id}, f)
        job.artefact_path = path
        job.baseline_accuracy = round(float(baseline), 4)
        job.adapter_accuracy = round(float(acc), 4)
        job.f1_score = round(float(f1), 4)
        job.per_label = per_label
        job.recall_at_k = rag
        job.eval_report = {
            "test_size": len(y_test), "labels": sorted(set(labels)),
            "baseline_accuracy": job.baseline_accuracy,
            "adapter_accuracy": job.adapter_accuracy,
            "f1_macro": job.f1_score,
            "per_label": per_label,
            "rag_recall_at_5": rag,
            "improvement": round(float(acc - baseline), 4),
            "note": "Local TF-IDF + logistic-regression adapter evaluated on a "
                    "held-out split of tenant-labelled examples. Not a fine-tune "
                    "of a large language model.",
        }
        job.status = "completed"
        job.progress = 1.0
        _log(job, "done", f"artefact={path}")
        db.add(TrainingRun(tenant_id=job.tenant_id, job_id=job.id,
                           run_name=f"{job.name or 'adapter'}-run",
                           params={"model": "tfidf+logreg", "max_features": 2000,
                                   "max_iter": 1000, "test_size": 0.25,
                                   "labels": sorted(set(labels))},
                           metrics={"accuracy": job.adapter_accuracy,
                                    "f1_macro": job.f1_score,
                                    "baseline_accuracy": job.baseline_accuracy,
                                    "rag_recall_at_5": rag.get("recall")},
                           status="completed"))
        db.commit()
    except Exception as exc:  # noqa: BLE001
        job.status = "failed"
        job.progress = 0.0
        job.error = str(exc)
        _log(job, "error", str(exc))
        db.add(TrainingRun(tenant_id=job.tenant_id, job_id=job.id,
                           run_name=f"{job.name or 'adapter'}-run",
                           params={}, metrics={}, status="failed"))
        db.commit()
    return job


def estimate_cloud_cost(examples: list[dict], provider: str) -> float:
    """Rough USD estimate for a cloud fine-tune (tokens ≈ chars/4)."""
    tokens = sum(len(str(e.get("text", ""))) for e in examples) // 4
    price = CLOUD_FINETUNE_PRICE_PER_1M.get(provider, 25.0)
    return round(tokens / 1_000_000 * price, 4)


def create_cloud_job(db: Session, job: TrainingJob, provider: str) -> TrainingJob:
    """Cloud fine-tune job definition. Honest: without credentials it
    fails with the cost estimate + what is missing. With credentials it
    is recorded as queued — the actual Bedrock/OpenAI fine-tune call is
    NOT made here (no fine-tune API is configured on this VM), and the
    job says so instead of pretending to train."""
    import os

    ver = db.query(DatasetVersion).filter(
        DatasetVersion.id == job.dataset_version_id).first()
    job.cloud_provider = provider
    job.cloud_cost_estimate = estimate_cloud_cost(ver.examples or [], provider) if ver else 0.0
    if provider == "anthropic":
        job.status = "failed"
        job.error = ("Anthropic (Claude) offers no general fine-tuning API, so a "
                     "cloud fine-tune cannot be submitted to it. Use Claude as an "
                     "inference provider via the router instead, or pick bedrock / "
                     "openai / gemini for fine-tuning.")
        _log(job, "gate", "anthropic has no fine-tune API")
        db.commit()
        return job
    if provider == "gemini":
        has_creds = bool(settings.GOOGLE_API_KEY)
    elif provider == "openai":
        has_creds = bool(settings.OPENAI_API_KEY)
    else:  # bedrock
        has_creds = bool(os.getenv("AWS_ACCESS_KEY_ID"))
    if not has_creds:
        job.status = "failed"
        job.error = (f"Cloud fine-tuning ({provider}) is not configured: it requires "
                     f"cloud GPUs or AWS Bedrock custom training plus credentials "
                     f"(estimated cost ${job.cloud_cost_estimate}). "
                     "Use the local_adapter job type for the local path.")
        _log(job, "gate", f"no {provider} credentials; estimate ${job.cloud_cost_estimate}")
        db.commit()
        return job
    job.status = "queued"
    job.error = ("Cloud credentials are present, but no fine-tune API call was made: "
                 "submitting a Bedrock/OpenAI fine-tune requires a configured "
                 "fine-tune job definition and is a manual step. This job is "
                 "recorded as queued with its cost estimate.")
    _log(job, "queued", f"estimate ${job.cloud_cost_estimate}; awaiting manual submission")
    db.commit()
    return job


def create_hf_lora_job(db: Session, job: TrainingJob) -> TrainingJob:
    """HF LoRA job definition. Requires transformers + peft + torch + a GPU
    (or a very patient CPU). Attempted 2026-12-05: pip dry-run resolved
    transformers 5.26.0 / peft 0.22.0 / torch 2.15.0 + ~30 CUDA packages
    (several GB); not installed here, no GPU on this VM. Never faked."""
    job.cloud_provider = "hf_lora"
    try:
        import transformers  # noqa: F401
        import peft  # noqa: F401
        import torch  # noqa: F401
        available = True
    except ImportError:
        available = False
    if not available:
        job.status = "failed"
        job.error = ("HF LoRA fine-tuning requires transformers + peft + torch "
                     "(several GB, GPU recommended). Not installed on this VM "
                     "(pip dry-run 2026-12-05 resolved torch 2.15.0 + ~30 CUDA "
                     "packages). Install with TMPDIR on a large disk + a GPU, "
                     "then re-run. Use local_adapter for the local path.")
        _log(job, "gate", "transformers/peft/torch not installed")
        db.commit()
        return job
    job.status = "queued"
    job.error = "HF libraries present; LoRA training itself is not run by this job type yet."
    db.commit()
    return job


def check_drift(db: Session, tenant_id: str, dataset_id: str) -> list[DriftAlert]:
    """Compare the latest two dataset versions' label distributions.
    A max per-label shift > 0.30 creates a DriftAlert (real metric)."""
    vers = (db.query(DatasetVersion).filter(
        DatasetVersion.dataset_id == dataset_id,
        DatasetVersion.tenant_id == tenant_id)
        .order_by(DatasetVersion.version).all())
    if len(vers) < 2:
        return []
    def dist(v):
        d = (v.quality_report or {}).get("label_distribution", {}) if v.quality_report else {}
        total = sum(d.values())
        return {k: (cnt / total if total else 0) for k, cnt in d.items()}
    old, new = dist(vers[-2]), dist(vers[-1])
    alerts = []
    for label in set(old) | set(new):
        delta = abs(new.get(label, 0.0) - old.get(label, 0.0))
        if delta > 0.30:
            a = DriftAlert(tenant_id=tenant_id, dataset_id=dataset_id,
                           metric="label_distribution",
                           baseline_value=round(old.get(label, 0.0), 4),
                           current_value=round(new.get(label, 0.0), 4),
                           delta=round(delta, 4),
                           detail={"label": label,
                                   "from_version": vers[-2].version,
                                   "to_version": vers[-1].version})
            db.add(a)
            alerts.append(a)
    db.commit()
    return alerts


def delete_dataset_data(db: Session, dataset: Dataset) -> dict:
    """Delete a dataset AND its artefacts: job artefact files, TrainingRun
    rows, jobs, versions, and chunk embeddings for source documents that
    no other dataset references. Returns counts — the caller deletes the
    Dataset row itself."""
    from app.models import ChunkEmbedding

    removed_files = 0
    version_ids = [v.id for v in dataset.versions]
    jobs = db.query(TrainingJob).filter(
        TrainingJob.dataset_version_id.in_(version_ids)).all() if version_ids else []
    for j in jobs:
        if j.artefact_path and os.path.exists(j.artefact_path):
            os.remove(j.artefact_path)
            removed_files += 1
        db.query(TrainingRun).filter(TrainingRun.job_id == j.id).delete()
        db.query(DriftAlert).filter(DriftAlert.job_id == j.id).delete()
        db.delete(j)
    # Chunk embeddings: only for docs no other dataset references.
    other_doc_ids: set[str] = set()
    for other in db.query(Dataset).filter(
            Dataset.tenant_id == dataset.tenant_id, Dataset.id != dataset.id).all():
        other_doc_ids |= set(other.source_document_ids or [])
    emb_removed = 0
    for doc_id in (dataset.source_document_ids or []):
        if doc_id in other_doc_ids:
            continue
        chunk_ids = [c.id for c in db.query(Chunk).filter(Chunk.document_id == doc_id).all()]
        if chunk_ids:
            emb_removed += db.query(ChunkEmbedding).filter(
                ChunkEmbedding.chunk_id.in_(chunk_ids)).delete()
    db.query(DriftAlert).filter(DriftAlert.dataset_id == dataset.id).delete()
    return {"artefact_files_removed": removed_files, "jobs_removed": len(jobs),
            "embeddings_removed": emb_removed}


def purge_expired_datasets(db: Session) -> list[str]:
    """Retention policy: datasets whose retention_days have elapsed are
    deleted (artefacts + embeddings included). Returns deleted ids."""
    now = datetime.now(timezone.utc)
    deleted = []
    for ds in db.query(Dataset).filter(Dataset.retention_days.isnot(None)).all():
        created = ds.created_at
        if created and created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if created and now - created > timedelta(days=ds.retention_days):
            delete_dataset_data(db, ds)
            db.delete(ds)
            deleted.append(ds.id)
    if deleted:
        db.commit()
    return deleted


def choose_adapter(db: Session, tenant_id: str, query_text: str):
    """Pick the adapter that should classify this Brain question.

    Returns (job, variant, label, confidence) or (None, None, None, None).
    A/B: an active ABTest splits deterministically by hash(query).
    Otherwise the currently deployed job is used. The adapter is a real
    trained classifier; its label is returned to the caller, never
    invented when no adapter is deployed.
    """
    import hashlib

    job = None
    variant = None
    ab = db.query(ABTest).filter(
        ABTest.tenant_id == tenant_id, ABTest.status == "active").first()
    if ab:
        h = int(hashlib.sha256(query_text.encode()).hexdigest(), 16) % 100
        variant = "B" if h < int(ab.traffic_split_b * 100) else "A"
        job_id = ab.job_b_id if variant == "B" else ab.job_a_id
        job = db.query(TrainingJob).filter(
            TrainingJob.id == job_id, TrainingJob.tenant_id == tenant_id).first()
        # Record the assignment for A/B comparison.
        m = dict(ab.metrics or {})
        key = f"variant_{variant}"
        m[key] = int(m.get(key, 0)) + 1
        ab.metrics = m
        db.commit()
    if job is None:
        job = db.query(TrainingJob).filter(
            TrainingJob.tenant_id == tenant_id, TrainingJob.status == "deployed").first()
        variant = "deployed" if job else None
    if job is None or not job.artefact_path or not os.path.exists(job.artefact_path):
        return None, None, None, None
    try:
        bundle = load_adapter(tenant_id, job.id)
        pipe = bundle["model"]
        label = str(pipe.predict([query_text])[0])
        conf = None
        if hasattr(pipe, "predict_proba"):
            try:
                proba = pipe.predict_proba([query_text])[0]
                conf = round(float(max(proba)), 4)
            except Exception:
                conf = None
        return job, variant, label, conf
    except Exception:
        return None, None, None, None


def deploy_job(db: Session, job: TrainingJob) -> TrainingJob:
    """Deploy: mark this job deployed, roll back any previously deployed job
    for the same dataset version lineage."""
    if job.status != "completed":
        raise ValueError(f"Only completed jobs can be deployed (job is {job.status})")
    if job.deployment_status in ("pending_approval", "rejected"):
        raise ValueError(
            f"Deployment is {job.deployment_status}: request and approve deployment first")
    prev = db.query(TrainingJob).filter(
        TrainingJob.tenant_id == job.tenant_id,
        TrainingJob.status == "deployed").all()
    for p in prev:
        p.status = "rolled_back"
    job.status = "deployed"
    job.deployed_at = datetime.now(timezone.utc)
    db.commit()
    return job


def load_adapter(tenant_id: str, job_id: str):
    """Load a deployed adapter artefact for inference (tenant-scoped path)."""
    path = os.path.join(ARTEFACT_DIR, tenant_id, f"{job_id}.pkl")
    if not os.path.exists(path):
        raise FileNotFoundError("Adapter artefact not found")
    with open(path, "rb") as f:
        return pickle.load(f)
