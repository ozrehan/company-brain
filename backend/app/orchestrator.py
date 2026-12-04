"""Task orchestrator (Phase 3).

State machine built on LangGraph (used as a dependency — see
ARCHITECTURE.md): plan -> execute -> verify -> escalate -> finish.
Each node is a pure function over a small serialisable state; all durable
state lives in the DB (Task / TaskStep / Job), so a worker restart resumes
from the last checkpoint instead of from scratch.

If LangGraph cannot be imported, the same helpers run through a plain
sequential fallback — the task model and the tests are identical either
way, and a fallback is audit-logged (it should never happen here).

Hardening in Phase 3:
- per-step timeline (started/finished/duration/attempts/checkpoint),
- parallel execution of independent steps (ThreadPoolExecutor, one DB
  session per thread, read-only steps only),
- conflict detection for write steps on the same entity,
- distinct final states: completed / partially_completed / failed /
  awaiting_approval / blocked_by_permissions / needs_info,
- permanent failure creates a dead-letter Job (DLQ), never fake success.
"""
import hashlib
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app import agents as agent_registry
from app import decisions, memory, tools
from app.audit import audit
from app.database import SessionLocal
from app.models import Job, Task, TaskStep

try:
    from langgraph.graph import END, StateGraph
    from typing import TypedDict
    LANGGRAPH_AVAILABLE = True
except Exception:  # noqa: BLE001
    LANGGRAPH_AVAILABLE = False

MAX_RETRIES = 2


# ---------------------------------------------------------------- plan ----

def plan_task(objective: str) -> list[dict]:
    """Decompose a request into steps. Only implemented agents are ever
    selected. Independent evidence-gathering steps are marked parallel."""
    obj = objective.lower()
    steps: list[dict] = []
    # Phase 6 agents: checked first so "executive summary" etc. route to
    # the right specialist instead of falling through to research.
    if any(k in obj for k in ("executive summary", "executive briefing", "prioritise", "prioritize operational")):
        steps.append({"agent_id": "executive", "tool": "agent_analyse",
                      "args": {"agent_id": "executive", "query": objective},
                      "label": "Executive: summarise situation and prioritise"})
    elif any(k in obj for k in ("engineering", "code review", "github issue", "pull request")):
        steps.append({"agent_id": "engineering", "tool": "agent_analyse",
                      "args": {"agent_id": "engineering", "query": objective},
                      "label": "Engineering: code and issue summary"})
    elif any(k in obj for k in ("procurement", "supplier", "contract")):
        steps.append({"agent_id": "procurement", "tool": "agent_analyse",
                      "args": {"agent_id": "procurement", "query": objective},
                      "label": "Procurement: supplier and contract summary"})
    elif any(k in obj for k in ("operations", "process health", "operational health")):
        steps.append({"agent_id": "operations", "tool": "agent_analyse",
                      "args": {"agent_id": "operations", "query": objective},
                      "label": "Operations: process health check"})
    elif any(k in obj for k in ("security", "audit log", "injection")):
        steps.append({"agent_id": "security", "tool": "agent_analyse",
                      "args": {"agent_id": "security", "query": objective},
                      "label": "Security: audit and injection review"})
    elif any(k in obj for k in ("finance", "invoice", "expense", "budget", "spend")):
        steps.append({"agent_id": "finance", "tool": "agent_analyse",
                      "args": {"agent_id": "finance", "query": objective},
                      "label": "Finance: analyse invoices and expenses"})
    elif any(k in obj for k in ("support", "ticket", "triage")):
        steps.append({"agent_id": "support", "tool": "agent_analyse",
                      "args": {"agent_id": "support", "query": objective},
                      "label": "Support: triage tickets"})
    elif any(k in obj for k in ("sales", "pipeline", "top customer")):
        steps.append({"agent_id": "sales", "tool": "agent_analyse",
                      "args": {"agent_id": "sales", "query": objective},
                      "label": "Sales: analyse pipeline"})
    elif any(k in obj for k in ("marketing", "campaign")):
        steps.append({"agent_id": "marketing", "tool": "agent_analyse",
                      "args": {"agent_id": "marketing", "query": objective},
                      "label": "Marketing: draft campaign outline"})
    elif any(k in obj for k in ("project", "milestone", "blocker")):
        steps.append({"agent_id": "project_mgmt", "tool": "agent_analyse",
                      "args": {"agent_id": "project_mgmt", "query": objective},
                      "label": "Project management: status, milestones, blockers"})
    elif any(k in obj for k in ("hr", "leave", "handbook", "employee")):
        steps.append({"agent_id": "hr", "tool": "agent_analyse",
                      "args": {"agent_id": "hr", "query": objective},
                      "label": "HR: answer from handbook and policies"})
    elif any(k in obj for k in ("csv", "data", "spreadsheet", "numbers")):
        steps.append({"agent_id": "data_analysis", "tool": "list_documents",
                      "args": {}, "label": "List data documents"})
        steps.append({"agent_id": "data_analysis", "tool": "search_knowledge",
                      "args": {"query": objective}, "label": "Analyse data documents"})
    elif any(k in obj for k in ("retention", "sales", "revenue", "customer", "analyse", "analyze", "why")):
        steps.append({"agent_id": "business_analyst", "tool": "search_knowledge",
                      "args": {"query": objective}, "label": "Gather evidence on the question",
                      "parallel": True, "parallel_group": "evidence"})
        steps.append({"agent_id": "research", "tool": "search_knowledge",
                      "args": {"query": "support response time pricing churn"},
                      "label": "Research supporting documents",
                      "parallel": True, "parallel_group": "evidence"})
    elif any(k in obj for k in ("summar", "document", "policy")):
        steps.append({"agent_id": "document_intelligence", "tool": "list_documents",
                      "args": {}, "label": "List available documents"})
        steps.append({"agent_id": "document_intelligence", "tool": "search_knowledge",
                      "args": {"query": objective}, "label": "Find relevant passages"})
    elif any(k in obj for k in ("csv", "data", "spreadsheet", "numbers")):
        steps.append({"agent_id": "data_analysis", "tool": "list_documents",
                      "args": {}, "label": "List data documents"})
        steps.append({"agent_id": "data_analysis", "tool": "search_knowledge",
                      "args": {"query": objective}, "label": "Analyse data documents"})
    else:
        steps.append({"agent_id": "research", "tool": "search_knowledge",
                      "args": {"query": objective}, "label": "Research company knowledge"})
    if "email" in obj or "draft" in obj:
        steps.append({"agent_id": "business_analyst", "tool": "draft_email",
                      "args": {"to": "team@company.example", "subject": "Draft",
                               "body": f"Draft prepared from task: {objective}"},
                      "label": "Draft communication (draft only, never sent)"})
    return steps


# ------------------------------------------------------------- helpers ----

def _step_key(step: dict) -> str:
    return hashlib.sha256(json.dumps(
        {"a": step["agent_id"], "t": step["tool"], "args": step.get("args", {})},
        sort_keys=True, default=str).encode()).hexdigest()[:16]


def _done_keys(db: Session, task_id: str) -> set[str]:
    keys = set()
    for s in db.query(TaskStep).filter(TaskStep.task_id == task_id,
                                       TaskStep.status == "done").all():
        keys.add(_step_key({"agent_id": s.agent_id, "tool": s.tool,
                            "args": s.input_data or {}}))
    return keys


def _record_step(db: Session, task: Task, step: dict, status: str,
                 output=None, error: str | None = None, attempts: int = 1,
                 started=None, finished=None) -> TaskStep:
    started = started or datetime.now(timezone.utc)
    finished = finished or datetime.now(timezone.utc)
    duration = int((finished - started).total_seconds() * 1000)
    rec = TaskStep(tenant_id=task.tenant_id, task_id=task.id,
                   agent_id=step["agent_id"], tool=step["tool"], status=status,
                   input_data=step.get("args", {}),
                   output_data=output if isinstance(output, dict) else {"result": output},
                   error=error, attempts=attempts,
                   started_at=started, finished_at=finished, duration_ms=duration,
                   checkpoint={"step_key": _step_key(step),
                               "verified": status == "done",
                               "output_keys": list(output.keys()) if isinstance(output, dict) else []})
    db.add(rec)
    db.commit()
    return rec


def _execute_step_fresh(task: Task, step: dict):
    """Execute one step in its own DB session (thread-safe for parallel
    groups). Returns (result, error, attempts). Retries with backoff."""
    last_error, attempts = None, 0
    for attempt in range(MAX_RETRIES + 1):
        attempts = attempt + 1
        db = SessionLocal()
        try:
            result = tools.execute_tool(db, task.tenant_id, task.created_by,
                                        step["tool"], step.get("args", {}),
                                        task_id=task.id)
            return result, None, attempts
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            time.sleep(0.05 * (2 ** attempt))
        finally:
            db.close()
    return None, last_error, attempts


def check_conflict(db: Session, task: Task, step: dict) -> str | None:
    """Two different tasks writing different payloads to the same entity
    (same document filename / profile / email) conflict. The second one
    is blocked and escalated, never silently overwriting the first."""
    if step["tool"] not in tools.WRITE_TOOLS and step["tool"] not in tools.HIGH_RISK:
        return None
    key = tools.entity_key(step["tool"], step.get("args", {}))
    if not key:
        return None
    mine = json.dumps(step.get("args", {}), sort_keys=True, default=str)
    for s in db.query(TaskStep).filter(TaskStep.task_id != task.id,
                                       TaskStep.status == "done").all():
        if s.tool != step["tool"]:
            continue
        if tools.entity_key(s.tool, s.input_data or {}) != key:
            continue
        if json.dumps(s.input_data or {}, sort_keys=True, default=str) != mine:
            return (f"Conflict: another task already wrote to {key} with "
                    f"different content (step {s.id}). Escalated for a human.")
    return None


def _all_search_empty(db: Session, task: Task) -> bool:
    steps = db.query(TaskStep).filter(TaskStep.task_id == task.id).all()
    searches = [s for s in steps if s.tool == "search_knowledge"]
    if not searches:
        return False
    return all(not (s.output_data or {}).get("results") for s in searches)


# ------------------------------------------------------- LangGraph graph ----

if LANGGRAPH_AVAILABLE:
    class GraphState(TypedDict, total=False):
        task_id: str
        tenant_id: str
        user_id: str
        step_index: int
        outcome: str
        last_error: str

    def _load_task(task_id: str) -> Task:
        db = SessionLocal()
        try:
            return db.query(Task).filter(Task.id == task_id).first()
        finally:
            db.close()

    def _node_plan(state: GraphState) -> GraphState:
        db = SessionLocal()
        try:
            task = db.query(Task).filter(Task.id == state["task_id"]).first()
            task.status = "running"
            similar = memory.find_similar_workflows(db, task.tenant_id, task.objective)
            plan = task.plan or plan_task(task.objective)
            task.plan = plan
            db.commit()
            high_risk = any(s.get("tool") in tools.HIGH_RISK for s in plan)
            decisions.log_decision(
                db, task.tenant_id,
                title=f"Execution plan for task: {task.title}",
                options=[{"agent_id": s["agent_id"], "tool": s["tool"]} for s in plan],
                evidence=[{"step": s.get("label", s["tool"])} for s in plan] +
                         ([{"similar_past_workflow": {"content": f.content[:300]}}
                           for f in similar] if similar else []),
                decision=f"Execute {len(plan)}-step plan via "
                         f"{', '.join(sorted({s['agent_id'] for s in plan}))}"
                         + (f" (consulted {len(similar)} similar past workflow(s))"
                            if similar else " (no similar past workflow found)"),
                decided_by="agent:orchestrator", confidence=0.7,
                risk="high" if high_risk else "low", task_id=task.id)
            return {"step_index": 0, "outcome": "continue", "last_error": ""}
        finally:
            db.close()

    def _node_execute(state: GraphState) -> GraphState:
        db = SessionLocal()
        try:
            task = db.query(Task).filter(Task.id == state["task_id"]).first()
            plan = task.plan or []
            done = _done_keys(db, task.id)
            idx = state.get("step_index", 0)
            while idx < len(plan) and _step_key(plan[idx]) in done:
                idx += 1
            if idx >= len(plan):
                return {"step_index": idx, "outcome": "done", "last_error": ""}
            # Parallel group: consecutive steps sharing a parallel_group.
            group = [plan[idx]]
            if plan[idx].get("parallel"):
                j = idx + 1
                while (j < len(plan) and plan[j].get("parallel")
                       and plan[j].get("parallel_group") == plan[idx].get("parallel_group")
                       and _step_key(plan[j]) not in done):
                    group.append(plan[j])
                    j += 1
            # Permission + conflict gates (write steps only).
            for step in group:
                agent = agent_registry.get_agent(step["agent_id"])
                if agent is None or agent.status != "implemented":
                    _record_step(db, task, step, "failed",
                                 error=f"Agent {step['agent_id']} is not implemented")
                    return {"step_index": idx + len(group), "outcome": "failed",
                            "last_error": f"Agent {step['agent_id']} not implemented"}
                if step["tool"] not in agent.tools:
                    task.status = "blocked_by_permissions"
                    task.blocked_reason = (f"Agent {step['agent_id']} is not allowed "
                                           f"to use tool {step['tool']}")
                    _record_step(db, task, step, "failed", error=task.blocked_reason)
                    db.commit()
                    return {"step_index": idx + len(group), "outcome": "blocked",
                            "last_error": task.blocked_reason}
                conflict = check_conflict(db, task, step)
                if conflict:
                    task.blocked_reason = conflict
                    _record_step(db, task, step, "failed", error=conflict)
                    db.commit()
                    return {"step_index": idx + len(group), "outcome": "blocked",
                            "last_error": conflict}
            started = datetime.now(timezone.utc)
            if len(group) > 1:
                with ThreadPoolExecutor(max_workers=len(group)) as ex:
                    results = list(ex.map(
                        lambda st: _execute_step_fresh(task, st), group))
            else:
                results = [_execute_step_fresh(task, group[0])]
            finished = datetime.now(timezone.utc)
            outcome = "continue"
            for step, (result, error, attempts) in zip(group, results):
                if error:
                    _record_step(db, task, step, "failed", error=error,
                                 attempts=attempts, started=started, finished=finished)
                    outcome, last = "failed", error
                else:
                    _record_step(db, task, step, "done", output=result,
                                 attempts=attempts, started=started, finished=finished)
                    if isinstance(result, dict) and result.get("status") == "approval_required":
                        outcome, last = "approval", ""
            return {"step_index": idx + len(group), "outcome": outcome,
                    "last_error": last if outcome == "failed" else ""}
        finally:
            db.close()

    def _node_verify(state: GraphState) -> GraphState:
        if state.get("outcome") in ("approval", "blocked", "failed"):
            return state
        db = SessionLocal()
        try:
            task = db.query(Task).filter(Task.id == state["task_id"]).first()
            plan = task.plan or []
            if state.get("step_index", 0) >= len(plan):
                if _all_search_empty(db, task):
                    task.needs_info_question = (
                        "No company evidence was found for this question. "
                        "Please upload the relevant documents or clarify "
                        "which system holds the answer.")
                    db.commit()
                    return {"outcome": "needs_info", "last_error": ""}
                return {"outcome": "done", "last_error": ""}
            return {"outcome": "continue", "last_error": ""}
        finally:
            db.close()

    def _node_escalate(state: GraphState) -> GraphState:
        db = SessionLocal()
        try:
            task = db.query(Task).filter(Task.id == state["task_id"]).first()
            outcome = state.get("outcome")
            if outcome == "approval":
                task.status = "awaiting_approval"
            elif outcome == "blocked":
                task.status = "blocked_by_permissions"
            elif outcome == "needs_info":
                task.status = "needs_info"
            db.commit()
            decisions.log_decision(
                db, task.tenant_id,
                title=f"Escalation for task: {task.title}",
                options=[{"status": "awaiting_approval"}, {"status": "blocked"},
                         {"status": "needs_info"}],
                evidence=[{"outcome": outcome},
                          {"error": state.get("last_error", "")}],
                decision=f"Escalated: task is {task.status}",
                decided_by="agent:orchestrator", confidence=0.9,
                risk="high" if outcome == "blocked" else "medium", task_id=task.id)
            return state
        finally:
            db.close()

    def _node_finish(state: GraphState) -> GraphState:
        db = SessionLocal()
        try:
            task = db.query(Task).filter(Task.id == state["task_id"]).first()
            steps = db.query(TaskStep).filter(TaskStep.task_id == task.id).all()
            done = [s for s in steps if s.status == "done"]
            failed = [s for s in steps if s.status == "failed"]
            outcome = state.get("outcome")
            if task.status in ("awaiting_approval", "blocked_by_permissions", "needs_info"):
                pass  # escalate node already set the terminal state
            elif outcome == "failed" or failed:
                task.status = "partially_completed" if done else "failed"
                # Dead-letter queue: permanent failure is recorded, never hidden.
                db.add(Job(tenant_id=task.tenant_id, kind="dead_letter",
                           ref_id=task.id, status="dead_letter",
                           error="; ".join((s.error or "") for s in failed)[:1000],
                           payload={"task_id": task.id,
                                    "failed_steps": [s.tool for s in failed]}))
            elif outcome == "done":
                task.status = "completed"
                task.result = _summarise_outputs(task.objective, [
                    s.output_data for s in done])
            db.commit()
            audit(db, "task.status", tenant_id=task.tenant_id, user_id=task.created_by,
                  detail={"task_id": task.id, "status": task.status})
            memory.record_fact(db, task.tenant_id, kind="workflow",
                               content=f"Task '{task.title}' finished with status "
                                       f"{task.status}. Objective: {task.objective[:200]}",
                               source_type="task", source_id=task.id, confidence=0.9)
            return state
        finally:
            db.close()

    def build_graph():
        g = StateGraph(GraphState)
        g.add_node("plan", _node_plan)
        g.add_node("execute", _node_execute)
        g.add_node("verify", _node_verify)
        g.add_node("escalate", _node_escalate)
        g.add_node("finish", _node_finish)
        g.set_entry_point("plan")
        g.add_edge("plan", "execute")
        g.add_edge("execute", "verify")
        g.add_conditional_edges("verify", lambda s: (
            "execute" if s.get("outcome") == "continue"
            else "escalate" if s.get("outcome") in ("approval", "blocked", "needs_info")
            else "finish"))
        g.add_edge("escalate", "finish")
        g.add_edge("finish", END)
        return g.compile()

    _GRAPH = None

    def get_graph():
        global _GRAPH
        if _GRAPH is None:
            _GRAPH = build_graph()
        return _GRAPH


def _run_sequential(db: Session, task: Task) -> Task:
    """Fallback when LangGraph is unavailable / raises: same helpers,
    sequential execution, skipping steps already checkpointed done."""
    task.status = "running"
    db.commit()
    plan = task.plan or plan_task(task.objective)
    task.plan = plan
    db.commit()
    done = _done_keys(db, task.id)
    failed, outputs = False, []
    for step in plan:
        if _step_key(step) in done:
            continue
        agent = agent_registry.get_agent(step["agent_id"])
        if agent is None or agent.status != "implemented":
            _record_step(db, task, step, "failed",
                         error=f"Agent {step['agent_id']} is not implemented")
            failed = True
            break
        started = datetime.now(timezone.utc)
        result, error, attempts = _execute_step_fresh(task, step)
        finished = datetime.now(timezone.utc)
        if error:
            _record_step(db, task, step, "failed", error=error, attempts=attempts,
                         started=started, finished=finished)
            failed = True
            break
        _record_step(db, task, step, "done", output=result, attempts=attempts,
                     started=started, finished=finished)
        outputs.append(result)
        if isinstance(result, dict) and result.get("status") == "approval_required":
            task.status = "awaiting_approval"
            db.commit()
            return task
    if task.status != "awaiting_approval":
        done_steps = db.query(TaskStep).filter(
            TaskStep.task_id == task.id, TaskStep.status == "done").count()
        if failed:
            task.status = "partially_completed" if done_steps else "failed"
        else:
            task.status = "completed"
            task.result = _summarise_outputs(task.objective, outputs)
    db.commit()
    return task


def run_task(db: Session, task: Task) -> Task:
    """Execute a task (primary: LangGraph state machine; fallback: sequential).
    State is persisted after every step, so a restart resumes from the
    last checkpoint instead of from scratch."""
    if LANGGRAPH_AVAILABLE:
        try:
            get_graph().invoke({"task_id": task.id, "tenant_id": task.tenant_id,
                                "user_id": task.created_by, "step_index": 0,
                                "outcome": "continue", "last_error": ""})
            db.expire_all()
            fresh = db.query(Task).filter(Task.id == task.id).first()
            return fresh or task
        except Exception as exc:  # noqa: BLE001 - never lose the task
            audit(db, "orchestrator.fallback", tenant_id=task.tenant_id,
                  user_id=task.created_by,
                  detail={"task_id": task.id, "error": str(exc)[:500]})
            db.expire_all()
            task = db.query(Task).filter(Task.id == task.id).first()
            return _run_sequential(db, task)
    return _run_sequential(db, task)


def _summarise_outputs(objective: str, outputs: list) -> str:
    parts = []
    for out in outputs:
        if isinstance(out, dict) and out.get("results"):
            for r in out["results"][:3]:
                parts.append(f"- {r['document_name']}: {r['text'][:300]}")
        elif isinstance(out, dict) and out.get("summary"):
            parts.append(str(out["summary"])[:500])
        elif isinstance(out, dict) and out.get("draft"):
            parts.append(f"Draft email prepared: {out['draft']['subject']}")
        elif isinstance(out, dict) and out.get("analysis"):
            a = out["analysis"]
            # Keep the numbers, not just the first 500 chars of the dict.
            bits = [f"{a.get('agent', 'agent')} analysis"]
            for key in ("totals", "averages", "anomalies", "top_values",
                        "policy_summary", "milestones", "blockers",
                        "high_priority_drafts", "row_count", "priorities",
                        "code_summary", "contract_terms", "process_health",
                        "recurring_problems", "audit_events", "injection_flags",
                        "recommended_actions", "open_items", "synced_sources"):
                if a.get(key) not in (None, {}, [], ""):
                    bits.append(f"{key}: {a[key]}")
            if a.get("executive_summary"):
                bits.append(f"executive_summary: {a['executive_summary'][:400]}")
            if a.get("campaign_outline"):
                bits.append(f"campaign_outline: {a['campaign_outline']}")
            if a.get("findings"):
                bits.append("findings: " + "; ".join(
                    f"{f.get('document')}: {f.get('text', '')[:200]}"
                    for f in a["findings"][:3]))
            parts.append("- " + " | ".join(str(b)[:800] for b in bits))
    body = "\n".join(parts) if parts else "No relevant company evidence was found."
    return f"Task: {objective}\nEvidence gathered:\n{body}"
