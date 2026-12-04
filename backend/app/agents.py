"""Agent registry: 15 specialised agents. Phase 6: all 15 are implemented
with real handlers; the orchestrator may route to any of them."""
from dataclasses import dataclass, field

IMPLEMENTED = {"research", "business_analyst", "document_intelligence",
               "data_analysis", "finance", "hr", "sales", "marketing",
               "support", "project_mgmt", "executive", "engineering",
               "procurement", "operations", "security"}


@dataclass
class AgentSpec:
    id: str
    name: str
    responsibilities: list[str]
    tools: list[str]
    model_preference: str
    limits: dict = field(default_factory=lambda: {"max_steps": 10, "max_tokens": 8000})
    status: str = "planned"


def _spec(agent_id, name, responsibilities, tools, model="local"):
    return AgentSpec(
        id=agent_id, name=name, responsibilities=responsibilities, tools=tools,
        model_preference=model,
        status="implemented" if agent_id in IMPLEMENTED else "planned")


AGENTS: dict[str, AgentSpec] = {
    a.id: a for a in [
        _spec("executive", "Executive Intelligence Agent",
              ["Summarise company situation", "Prioritise operational problems",
               "Prepare executive briefings"],
              ["search_knowledge", "summarise_document", "agent_analyse"], "openai"),
        _spec("research", "Research Agent",
              ["Investigate questions across company knowledge",
               "Gather evidence with citations"],
              ["search_knowledge", "summarise_document"]),
        _spec("business_analyst", "Business Analyst Agent",
              ["Analyse business data and trends", "Identify root causes",
               "Recommend corrective actions"],
              ["search_knowledge", "analyse_csv_summary", "draft_email"]),
        _spec("finance", "Finance Agent",
              ["Review invoices, budgets and spend", "Flag anomalies"],
              ["search_knowledge", "analyse_csv_summary", "agent_analyse"], "openai"),
        _spec("hr", "HR Agent",
              ["Answer policy questions", "Summarise handbooks"],
              ["search_knowledge", "summarise_document", "agent_analyse"]),
        _spec("sales", "Sales Agent",
              ["Analyse pipeline and retention", "Draft customer follow-ups"],
              ["search_knowledge", "draft_email", "agent_analyse"]),
        _spec("marketing", "Marketing Agent",
              ["Summarise campaigns", "Draft content (approval-gated)"],
              ["search_knowledge", "draft_email", "agent_analyse"]),
        _spec("support", "Customer Support Agent",
              ["Summarise support conversations", "Draft replies (approval-gated)"],
              ["search_knowledge", "draft_email", "agent_analyse"]),
        _spec("engineering", "Engineering Agent",
              ["Summarise technical docs", "Analyse code tasks"],
              ["search_knowledge", "summarise_document", "agent_analyse"], "ollama"),
        _spec("project_mgmt", "Project Management Agent",
              ["Track project status", "Create task notes"],
              ["search_knowledge", "create_task_note", "list_documents", "agent_analyse"]),
        _spec("document_intelligence", "Document Intelligence Agent",
              ["Extract and summarise documents", "Classify document content"],
              ["search_knowledge", "summarise_document", "list_documents", "create_document", "export_data"]),
        _spec("data_analysis", "Data Analysis Agent",
              ["Summarise CSV/structured data", "Compute basic statistics"],
              ["analyse_csv_summary", "search_knowledge", "list_documents"]),
        _spec("procurement", "Procurement Agent",
              ["Summarise supplier records", "Flag contract terms"],
              ["search_knowledge", "summarise_document", "agent_analyse"]),
        _spec("operations", "Operations Agent",
              ["Monitor operational docs", "Surface recurring problems"],
              ["search_knowledge", "list_documents", "agent_analyse"]),
        _spec("security", "Security Monitoring Agent",
              ["Review access and audit logs", "Flag policy violations"],
              ["list_documents", "search_knowledge", "agent_analyse"]),
    ]
}


def list_agents() -> list[dict]:
    return [a.__dict__ for a in AGENTS.values()]


def get_agent(agent_id: str) -> AgentSpec | None:
    return AGENTS.get(agent_id)
