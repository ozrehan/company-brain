"""SQLAlchemy models. Every tenant-owned row carries tenant_id (workspace id).

Tenant isolation rule: no query for tenant data may run without filtering on
tenant_id, and tenant_id is always derived server-side from the JWT
membership, never accepted from the client as an authority.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text,
)
from sqlalchemy.orm import relationship

from app.database import Base


def _id():
    return str(uuid.uuid4())


def _now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=_id)
    email = Column(String, unique=True, nullable=False, index=True)
    full_name = Column(String, nullable=False)
    password_hash = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    # Demo sessions (POST /api/v1/auth/demo): short-lived, no password
    # login, scoped to exactly one demo workspace. See app/demo.py.
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime, default=_now)
    memberships = relationship("Membership", back_populates="user")


class Workspace(Base):
    """A workspace IS a tenant."""
    __tablename__ = "workspaces"
    id = Column(String, primary_key=True, default=_id)
    name = Column(String, nullable=False)
    industry = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    # True only for demo workspaces (POST /api/v1/auth/demo). A demo
    # workspace is tenant-isolated like any other; the flag only labels
    # it in the UI and lets the demo endpoint find/rate-limit them.
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime, default=_now)
    memberships = relationship("Membership", back_populates="workspace")


class Membership(Base):
    __tablename__ = "memberships"
    id = Column(String, primary_key=True, default=_id)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    role = Column(String, nullable=False, default="member")  # owner|admin|member|viewer
    created_at = Column(DateTime, default=_now)
    user = relationship("User", back_populates="memberships")
    workspace = relationship("Workspace", back_populates="memberships")


class Document(Base):
    __tablename__ = "documents"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=True)
    size_bytes = Column(Integer, nullable=False, default=0)
    sha256 = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="indexed")  # indexed|processing|failed
    pii_flagged = Column(Boolean, default=False)
    pii_types = Column(JSON, default=list)
    uploaded_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=_now)
    chunks = relationship("Chunk", back_populates="document", cascade="all, delete-orphan")


class Chunk(Base):
    __tablename__ = "chunks"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False, index=True)
    text = Column(Text, nullable=False)
    chunk_index = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=_now)
    document = relationship("Document", back_populates="chunks")


class ChunkEmbedding(Base):
    """One stored vector per chunk (Phase 2). SQLite dev: JSON list in
    vector_json. Postgres prod: pgvector column in migrations/002
    (chunk_embeddings.embedding vector(384)) — same logical table."""
    __tablename__ = "chunk_embeddings"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    chunk_id = Column(String, ForeignKey("chunks.id"), nullable=False, unique=True, index=True)
    model_name = Column(String, nullable=False)
    dim = Column(Integer, nullable=False, default=384)
    vector_json = Column(Text, nullable=False)  # JSON list[float], unit-normalised
    text_hash = Column(String, nullable=False)  # sha256 of chunk text; drives incremental re-index
    created_at = Column(DateTime, default=_now)


class RouterDecision(Base):
    """Persisted router decision (Phase 2): the in-memory list in router.py
    is kept for compat, but the durable record lives here."""
    __tablename__ = "router_decisions"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, nullable=True, index=True)  # None = system eval run
    task_type = Column(String, nullable=False)
    complexity = Column(Integer, default=2)
    sensitivity = Column(String, default="internal")
    provider = Column(String, nullable=False)
    model = Column(String, nullable=False)
    reason = Column(Text, nullable=True)
    fallback = Column(JSON, default=list)
    est_cost = Column(Float, default=0.0)
    est_latency_ms = Column(Integer, default=0)
    created_at = Column(DateTime, default=_now)


class EvalRun(Base):
    """One provider evaluated on one task in the router eval harness."""
    __tablename__ = "eval_runs"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, nullable=True, index=True)
    task_type = Column(String, nullable=False)
    provider = Column(String, nullable=False)
    model = Column(String, nullable=False)
    accuracy = Column(Float, nullable=True)  # 1.0 correct / 0.0 wrong / None skipped
    latency_ms = Column(Integer, nullable=True)
    est_cost = Column(Float, nullable=True)
    status = Column(String, nullable=False, default="done")  # done|failed|skipped
    detail = Column(JSON, default=dict)
    created_at = Column(DateTime, default=_now)


class MemoryConflict(Base):
    """Two pieces of company knowledge that contradict each other.
    Both are surfaced, never silently overwritten."""
    __tablename__ = "memory_conflicts"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    topic = Column(String, nullable=False)
    detail = Column(Text, nullable=False)
    fact_a_id = Column(String, nullable=True)
    fact_b_id = Column(String, nullable=True)
    source_a = Column(String, nullable=True)  # document/fact name
    source_b = Column(String, nullable=True)
    resolved = Column(Boolean, default=False)
    created_at = Column(DateTime, default=_now)


class CompanyProfile(Base):
    """Editable company context (Phase 2): industry, products, departments,
    goals, policies, mission. Brain Q&A prepends a compact block built from
    this + top graph entities + recent decisions — never whole documents."""
    __tablename__ = "company_profiles"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, unique=True, index=True)
    industry = Column(String, nullable=True)
    mission = Column(Text, nullable=True)
    products = Column(JSON, default=list)
    departments = Column(JSON, default=list)
    goals = Column(JSON, default=list)
    policies = Column(JSON, default=list)
    updated_by = Column(String, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class Conversation(Base):
    __tablename__ = "conversations"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    title = Column(String, nullable=True)
    created_at = Column(DateTime, default=_now)
    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    conversation_id = Column(String, ForeignKey("conversations.id"), nullable=False, index=True)
    role = Column(String, nullable=False)  # user|assistant
    content = Column(Text, nullable=False)
    citations = Column(JSON, default=list)
    created_at = Column(DateTime, default=_now)
    conversation = relationship("Conversation", back_populates="messages")


class Task(Base):
    __tablename__ = "tasks"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    title = Column(String, nullable=False)
    objective = Column(Text, nullable=False)
    status = Column(String, nullable=False, default="pending")
    # pending|planning|running|awaiting_approval|completed|partially_completed|failed|blocked
    idempotency_key = Column(String, unique=True, nullable=True, index=True)
    plan = Column(JSON, default=list)
    result = Column(Text, nullable=True)
    workflow_template = Column(String, nullable=True)  # Phase 6: retention|product_launch|quarterly_review
    parent_task_id = Column(String, ForeignKey("tasks.id"), nullable=True)  # Phase 6: child of a workflow run
    needs_info_question = Column(Text, nullable=True)  # Phase 3: human escalation
    blocked_reason = Column(Text, nullable=True)  # Phase 3: conflict / permission
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)
    steps = relationship("TaskStep", back_populates="task", cascade="all, delete-orphan")


class TaskStep(Base):
    __tablename__ = "task_steps"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=False, index=True)
    agent_id = Column(String, nullable=False)
    tool = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")  # pending|running|done|failed|skipped
    input_data = Column(JSON, default=dict)
    output_data = Column(JSON, default=dict)
    error = Column(Text, nullable=True)
    attempts = Column(Integer, default=0)
    started_at = Column(DateTime, nullable=True)  # Phase 3 timeline
    finished_at = Column(DateTime, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    checkpoint = Column(JSON, default=dict)  # Phase 3: resume point per step
    created_at = Column(DateTime, default=_now)
    task = relationship("Task", back_populates="steps")


# ---- Phase 3: background jobs, execution records -------------------------

class Job(Base):
    """Persistent background job (Phase 3). The in-process worker and the
    Celery worker both consume this table, so a queued job survives an app
    restart. status dead_letter = retries exhausted (DLQ)."""
    __tablename__ = "jobs"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)  # task_run|reindex|training|scheduled_check|export
    ref_id = Column(String, nullable=True)  # task_id / document_id / training_job_id
    idempotency_key = Column(String, nullable=True, index=True)
    status = Column(String, nullable=False, default="queued")
    # queued|running|done|failed|cancelled|dead_letter
    payload = Column(JSON, default=dict)
    result = Column(JSON, default=dict)
    error = Column(Text, nullable=True)
    attempts = Column(Integer, default=0)
    max_retries = Column(Integer, default=3)
    next_run_at = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now)


class ExecutionRecord(Base):
    """One verified execution of an approved action (Phase 3). One row per
    approval_id (unique) — re-approving cannot execute twice. `verified`
    is True only when the artefact was checked to exist afterwards."""
    __tablename__ = "execution_records"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    approval_id = Column(String, nullable=True, unique=True, index=True)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=True)
    action = Column(String, nullable=False)
    status = Column(String, nullable=False, default="executed")
    # executed|failed|blocked|skipped
    delivery = Column(String, nullable=True)  # outbox|smtp|file|database|none
    artefact_path = Column(String, nullable=True)  # relative path under UPLOAD_DIR
    artefact_kind = Column(String, nullable=True)  # email|document|export|profile
    verified = Column(Boolean, default=False)
    detail = Column(JSON, default=dict)
    executed_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now)


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    agent_id = Column(String, nullable=False)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=True)
    status = Column(String, nullable=False, default="completed")
    summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now)


class AuditLog(Base):
    """Append-only: no update/delete endpoints exist for this table."""
    __tablename__ = "audit_logs"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, nullable=True, index=True)
    user_id = Column(String, nullable=True)
    event = Column(String, nullable=False, index=True)
    detail = Column(JSON, default=dict)
    created_at = Column(DateTime, default=_now)


class Approval(Base):
    __tablename__ = "approvals"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=True)
    action = Column(String, nullable=False)  # e.g. send_email, delete_document
    payload = Column(JSON, default=dict)
    status = Column(String, nullable=False, default="pending")  # pending|approved|rejected
    requested_by = Column(String, ForeignKey("users.id"), nullable=False)
    decided_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now)
    decided_at = Column(DateTime, nullable=True)


class Integration(Base):
    __tablename__ = "integrations"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    provider = Column(String, nullable=False)  # google_workspace|microsoft365|slack|github
    status = Column(String, nullable=False, default="disconnected")
    # disconnected|connected|not_configured|error
    last_sync_at = Column(DateTime, nullable=True)
    config = Column(JSON, default=dict)  # never store raw secrets here
    created_at = Column(DateTime, default=_now)


class IntegrationSyncLog(Base):
    """One sync run per provider (Phase 4): fetched/new counts, cursor,
    status, error. The audit trail for incremental sync."""
    __tablename__ = "integration_sync_logs"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    provider = Column(String, nullable=False)
    status = Column(String, nullable=False, default="done")  # done|error
    items_synced = Column(Integer, default=0)  # fetched this run
    items_new = Column(Integer, default=0)  # actually ingested (not duplicates)
    cursor = Column(String, nullable=True)  # max updated_at seen
    error = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, default=_now)


class WebhookEvent(Base):
    """Inbound webhook, stored with its signature verdict (Phase 4).
    Invalid signatures are recorded and never processed."""
    __tablename__ = "webhook_events"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=True, index=True)
    provider = Column(String, nullable=False)
    event_type = Column(String, nullable=False)
    external_id = Column(String, nullable=True)
    payload = Column(JSON, default=dict)
    signature_valid = Column(Boolean, default=False)
    processed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=_now)


class ModelConfig(Base):
    __tablename__ = "model_configs"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    provider = Column(String, nullable=False, default="local")
    model_name = Column(String, nullable=False, default="local-extractive")
    task_type = Column(String, nullable=True)
    enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=_now)


# ---- Phase 1 add-on: Training Centre, Decisions, Memory, Policy, Vault ----

class Dataset(Base):
    """A tenant dataset built from already-ingested documents (+ optional labels)."""
    __tablename__ = "datasets"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    consent_given = Column(Boolean, default=False)  # customer consent to train on it
    source_document_ids = Column(JSON, default=list)
    retention_days = Column(Integer, nullable=True)  # Phase 5: None = keep until deleted
    pii_redact = Column(Boolean, default=False)  # Phase 5: redact PII in examples
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=_now)
    versions = relationship("DatasetVersion", back_populates="dataset", cascade="all, delete-orphan")


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    dataset_id = Column(String, ForeignKey("datasets.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    status = Column(String, nullable=False, default="draft")
    # draft|awaiting_approval|approved|rejected
    example_count = Column(Integer, default=0)
    dedup_removed = Column(Integer, default=0)
    pii_flagged = Column(Boolean, default=False)
    pii_types = Column(JSON, default=list)
    examples = Column(JSON, default=list)  # [{"text": ..., "label": ...}]
    quality_report = Column(JSON, default=dict)  # Phase 5: counts, label dist, PII, schema
    schema = Column(JSON, default=dict)  # Phase 5: detected columns/types for tabular docs
    approved_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now)
    dataset = relationship("Dataset", back_populates="versions")


class TrainingJob(Base):
    __tablename__ = "training_jobs"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    dataset_version_id = Column(String, ForeignKey("dataset_versions.id"), nullable=False)
    name = Column(String, nullable=False)
    job_type = Column(String, nullable=False, default="local_adapter")
    # local_adapter | cloud_finetune (requires cloud GPUs / Bedrock)
    status = Column(String, nullable=False, default="queued")
    # queued|running|completed|failed|deployed|rolled_back
    artefact_path = Column(String, nullable=True)
    baseline_accuracy = Column(Float, nullable=True)
    adapter_accuracy = Column(Float, nullable=True)
    f1_score = Column(Float, nullable=True)  # Phase 5: macro F1 on held-out split
    per_label = Column(JSON, default=dict)  # Phase 5: {label: {precision, recall, f1}}
    recall_at_k = Column(JSON, default=dict)  # Phase 5: {"k": 5, "recall": ...} RAG eval
    progress = Column(Float, default=0.0)  # Phase 5: 0.0-1.0
    logs = Column(JSON, default=list)  # Phase 5: [{"step": ..., "detail": ...}]
    deployment_status = Column(String, default="not_required")  # Phase 5: not_required|pending_approval|approved|rejected
    deployed_at = Column(DateTime, nullable=True)  # Phase 5
    cloud_provider = Column(String, nullable=True)  # Phase 5: bedrock|openai|None
    cloud_cost_estimate = Column(Float, nullable=True)  # Phase 5: USD estimate
    eval_report = Column(JSON, default=dict)
    error = Column(Text, nullable=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class TrainingRun(Base):
    """MLflow-style run record (Phase 5). No MLflow server required: the
    run, its params, metrics and artefact pointer live in the DB."""
    __tablename__ = "training_runs"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    job_id = Column(String, ForeignKey("training_jobs.id"), nullable=False, index=True)
    run_name = Column(String, nullable=False)
    params = Column(JSON, default=dict)
    metrics = Column(JSON, default=dict)
    status = Column(String, nullable=False, default="completed")  # completed|failed
    created_at = Column(DateTime, default=_now)


class ABTest(Base):
    """A/B routing between two deployed adapters (Phase 5). Traffic is split
    deterministically by hash(query) so the same question always hits the
    same variant within a test."""
    __tablename__ = "ab_tests"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    job_a_id = Column(String, ForeignKey("training_jobs.id"), nullable=False)
    job_b_id = Column(String, ForeignKey("training_jobs.id"), nullable=False)
    traffic_split_b = Column(Float, default=0.5)  # fraction of queries to B
    status = Column(String, nullable=False, default="active")  # active|completed|cancelled
    winner_job_id = Column(String, nullable=True)
    metrics = Column(JSON, default=dict)  # {"A": {...}, "B": {...}} observed counts
    created_at = Column(DateTime, default=_now)


class DriftAlert(Base):
    """Drift / distribution-shift alert (Phase 5): label distribution or
    retrieval recall moved materially between dataset versions."""
    __tablename__ = "drift_alerts"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    dataset_id = Column(String, ForeignKey("datasets.id"), nullable=True)
    job_id = Column(String, ForeignKey("training_jobs.id"), nullable=True)
    metric = Column(String, nullable=False)  # label_distribution|rag_recall
    baseline_value = Column(Float, nullable=True)
    current_value = Column(Float, nullable=True)
    delta = Column(Float, nullable=True)
    detail = Column(JSON, default=dict)
    created_at = Column(DateTime, default=_now)


class Decision(Base):
    """Decision record: options, evidence, decision, maker, confidence, outcome."""
    __tablename__ = "decisions"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=True)
    title = Column(String, nullable=False)
    options = Column(JSON, default=list)
    evidence = Column(JSON, default=list)  # citations {document_name, text, score}
    decision = Column(String, nullable=False)
    decided_by = Column(String, nullable=False)  # agent:<id> | human:<user_id>
    confidence = Column(Float, nullable=True)
    risk = Column(String, nullable=False, default="low")  # low|medium|high
    status = Column(String, nullable=False, default="pending")
    # pending|approved|rejected|auto_approved|executed
    outcome = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now)
    decided_at = Column(DateTime, nullable=True)


class MemoryFact(Base):
    """Persistent memory fact with provenance. Never in-memory-only."""
    __tablename__ = "memory_facts"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)  # fact|decision|conversation|workflow|entity
    content = Column(Text, nullable=False)
    source_type = Column(String, nullable=True)  # document|conversation|task|user
    source_id = Column(String, nullable=True)
    source_name = Column(String, nullable=True)
    confidence = Column(Float, nullable=True)
    version = Column(Integer, default=1)
    superseded_by = Column(String, nullable=True)
    valid_from = Column(DateTime, nullable=True)
    valid_to = Column(DateTime, nullable=True)
    conflict_flag = Column(Boolean, default=False)
    conflict_with_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=_now)


class Entity(Base):
    """Knowledge-graph node (Phase 1: lightweight extraction; Phase 2: full KG)."""
    __tablename__ = "entities"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    name = Column(String, nullable=False, index=True)
    entity_type = Column(String, nullable=False, default="thing")
    source_document_id = Column(String, ForeignKey("documents.id"), nullable=True)
    chunk_id = Column(String, ForeignKey("chunks.id"), nullable=True)
    confidence = Column(Float, default=0.5)
    created_at = Column(DateTime, default=_now)


class Relationship(Base):
    """Knowledge-graph edge: subject --relation--> object."""
    __tablename__ = "relationships"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    subject_id = Column(String, ForeignKey("entities.id"), nullable=False)
    relation = Column(String, nullable=False)
    object_id = Column(String, ForeignKey("entities.id"), nullable=False)
    source_document_id = Column(String, ForeignKey("documents.id"), nullable=True)
    chunk_id = Column(String, ForeignKey("chunks.id"), nullable=True)
    confidence = Column(Float, default=0.5)
    created_at = Column(DateTime, default=_now)


class AutonomyPolicy(Base):
    """Tenant autonomy policy: what the Brain may do without asking."""
    __tablename__ = "autonomy_policies"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, unique=True)
    auto_approve_low_risk = Column(Boolean, default=True)
    auto_approve_medium_risk = Column(Boolean, default=False)
    allow_draft_email = Column(Boolean, default=True)
    allow_external_send = Column(Boolean, default=False)
    max_agent_steps = Column(Integer, default=10)
    updated_by = Column(String, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


# ---- Phase 6: Advanced Autonomy — monitors, alerts, eval recommendations ----

class Monitor(Base):
    """A proactive monitor (Phase 6): scheduled check that creates a real
    task + alert when its condition triggers. Runs via the worker."""
    __tablename__ = "monitors"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    kind = Column(String, nullable=False)  # retention|doc_change|integration_health|cost
    config = Column(JSON, default=dict)  # {"churn_max": 3.0} / {"budget": 10.0} ...
    threshold = Column(Float, nullable=True)
    enabled = Column(Boolean, default=True)
    last_run_at = Column(DateTime, nullable=True)
    last_value = Column(Float, nullable=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=_now)


class Alert(Base):
    """An alert raised by a monitor (Phase 6), linked to the task it created."""
    __tablename__ = "alerts"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    monitor_id = Column(String, ForeignKey("monitors.id"), nullable=True)
    kind = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    evidence = Column(JSON, default=dict)
    task_id = Column(String, ForeignKey("tasks.id"), nullable=True)
    status = Column(String, nullable=False, default="open")  # open|acknowledged|resolved
    created_at = Column(DateTime, default=_now)


class EvalRecommendation(Base):
    """A continuous-evaluation recommendation (Phase 6). Recorded, never
    auto-applied to production config without human approval."""
    __tablename__ = "eval_recommendations"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=True, index=True)
    kind = Column(String, nullable=False)  # router|retraining|retrieval|drift
    metric_name = Column(String, nullable=True)
    baseline_value = Column(Float, nullable=True)
    current_value = Column(Float, nullable=True)
    detail = Column(Text, nullable=False)
    status = Column(String, nullable=False, default="open")  # open|approved|rejected|applied
    created_at = Column(DateTime, default=_now)


class Credential(Base):
    """Vault metadata ONLY. The secret itself is stored encrypted (Fernet)
    and is never returned by any API."""
    __tablename__ = "credentials"
    id = Column(String, primary_key=True, default=_id)
    tenant_id = Column(String, ForeignKey("workspaces.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    provider = Column(String, nullable=False)
    encrypted_value = Column(Text, nullable=False)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=_now)
    rotated_at = Column(DateTime, nullable=True)
