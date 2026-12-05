"""Pydantic v2 schemas with strict validation."""
from pydantic import BaseModel, EmailStr, Field

from typing import Any


class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    email: str


class DemoOut(BaseModel):
    """Response for POST /api/v1/auth/demo: a short-lived demo session."""
    access_token: str
    token_type: str = "bearer"
    user_id: str
    email: str
    workspace_id: str
    workspace_name: str
    is_demo: bool = True
    expires_in_minutes: int


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    industry: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class WorkspaceOut(BaseModel):
    id: str
    name: str
    industry: str | None
    description: str | None
    role: str
    is_demo: bool = False


class MemberIn(BaseModel):
    email: EmailStr
    role: str = Field(default="member", pattern="^(owner|admin|member|viewer)$")


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    top_k: int = Field(default=5, ge=1, le=20)


class CitationOut(BaseModel):
    document_id: str
    document_name: str
    chunk_id: str
    text: str
    score: float
    vector: float | None = None
    tfidf: float | None = None
    fts: float | None = None
    graph_expanded: bool = False


class AskOut(BaseModel):
    answer: str
    citations: list[CitationOut]
    provider: str
    model: str
    conversation_id: str
    adapter_label: str | None = None  # Phase 5: deployed adapter classification
    adapter_job_id: str | None = None
    adapter_confidence: float | None = None
    ab_variant: str | None = None


class TaskIn(BaseModel):
    objective: str = Field(min_length=1, max_length=4000)
    title: str | None = Field(default=None, max_length=200)
    idempotency_key: str | None = None


class ApprovalDecideIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")


class IntegrationConnectIn(BaseModel):
    provider: str = Field(pattern="^(google_workspace|microsoft365|slack|teams|github|gitlab|jira|linear|notion|salesforce|hubspot|servicenow|postgres|mysql|internal_api)$")
    client_id: str | None = None
    client_secret: str | None = None  # accepted only to validate presence; never stored


class ModelConfigIn(BaseModel):
    provider: str = Field(pattern="^(local|openai|ollama|bedrock|anthropic|gemini)$")
    model_name: str = Field(min_length=1, max_length=120)
    task_type: str | None = None
    enabled: bool = True


class DatasetIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    source_document_ids: list[str] = Field(default_factory=list)
    consent_given: bool = False
    examples: list[dict] = Field(default_factory=list)
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    pii_redact: bool = False


class TrainingJobIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    job_type: str = Field(default="local_adapter", pattern="^(local_adapter|cloud_finetune|hf_lora)$")
    cloud_provider: str | None = Field(default=None, pattern="^(bedrock|openai|gemini|anthropic)$")


class ABTestIn(BaseModel):
    job_a_id: str
    job_b_id: str
    traffic_split_b: float = Field(default=0.5, ge=0.0, le=1.0)


class RetentionIn(BaseModel):
    retention_days: int | None = Field(default=None, ge=1, le=3650)


class ABCompleteIn(BaseModel):
    winner_job_id: str


class PolicyIn(BaseModel):
    auto_approve_low_risk: bool = True
    auto_approve_medium_risk: bool = False
    allow_draft_email: bool = True
    allow_external_send: bool = False
    max_agent_steps: int = Field(default=10, ge=1, le=50)


class DecisionDecideIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")


class CredentialIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    provider: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=2000)


class MemoryFactIn(BaseModel):
    kind: str = Field(default="fact", pattern="^(fact|decision|conversation|workflow|entity)$")
    content: str = Field(min_length=1, max_length=4000)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class CompanyProfileIn(BaseModel):
    industry: str | None = Field(default=None, max_length=120)
    mission: str | None = Field(default=None, max_length=2000)
    products: list[str] = Field(default_factory=list)
    departments: list[str] = Field(default_factory=list)
    goals: list[str] = Field(default_factory=list)
    policies: list[str] = Field(default_factory=list)


class DecisionOutcomeIn(BaseModel):
    outcome: str = Field(min_length=1, max_length=2000)
