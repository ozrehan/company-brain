"""Company Brain chat: hybrid retrieval -> model router -> provider -> answer
with citations. Retrieved content is treated as untrusted data; injection
phrases inside documents are flagged and never acted on.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import retrieval, security, tools
from app.audit import audit
from app.company_context import (build_company_context,
                                 is_general_company_question)
from app.database import get_db
from app.models import Conversation, Message, User
from app.router import complete_with_fallback, persist_router_decision, route
from app.schemas import AskIn, AskOut, CitationOut

router = APIRouter(prefix="/workspaces/{workspace_id}/brain", tags=["brain"])


@router.post("/ask", response_model=AskOut)
def ask(workspace_id: str, data: AskIn,
        user: User = Depends(security.get_current_user),
        db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    # Phase 2: vector + FTS + TF-IDF (RRF) + graph expansion.
    results = retrieval.search_with_graph(db, workspace_id, data.question, top_k=data.top_k)
    # Company context: compact profile + entities + recent decisions block.
    # The profile is context, NOT the answer: it is only added as a cited
    # passage when the question is actually about the company in general
    # ("What products do we sell?"), never for a specific question that
    # merely shares a word with it ("Why did retention drop?" shares
    # "retention" with a profile goal, but the answer is in the memo).
    # And it is scored on the SAME scale as real chunks — half the best
    # retrieved score, so it can never outrank a document passage. The
    # old code hard-coded 0.95 and put it first, which the UI showed as
    # "Match 95%" while the memo that held the answer showed "Match 5%".
    ctx = build_company_context(db, workspace_id)
    # The question type alone decides: a general company question is
    # answered from the profile whether or not it shares a word with a
    # profile value ("What products do we sell?" shares no word with the
    # value "Acme Cloud" — the word-overlap check used to reject it).
    if ctx["text"] and is_general_company_question(data.question):
        top_score = max((r["score"] for r in results), default=0.5)
        results = results + [{
            "chunk_id": "profile", "document_id": "profile",
            "document_name": "Company Profile", "text": ctx["text"],
            "score": round(0.5 * top_score, 4), "vector": 0.0, "tfidf": 0.0,
            "fts": 0.0, "graph_expanded": False,
        }]
        results.sort(key=lambda r: r["score"], reverse=True)
    # Prompt-injection defence: flag (do not act on) instruction-like content
    # found inside retrieved chunks.
    injection = any(tools.scan_for_injection(r["text"]) for r in results)
    decision = route(task_type="qa", complexity=2, sensitivity="internal",
                     context_tokens=sum(len(r["text"]) // 4 for r in results))
    persist_router_decision(db, workspace_id, decision, "qa", 2, "internal")
    completion, tried, errors = complete_with_fallback(decision, data.question, results)
    answer = completion.text
    # Phase 5: a deployed (or A/B) adapter actually classifies the question.
    adapter_job, ab_variant, adapter_label, adapter_conf = (None, None, None, None)
    try:
        from app import training as training_mod
        adapter_job, ab_variant, adapter_label, adapter_conf = training_mod.choose_adapter(
            db, workspace_id, data.question)
    except Exception:
        adapter_job, ab_variant, adapter_label, adapter_conf = (None, None, None, None)
    if adapter_label and adapter_job is not None:
        conf_txt = f" (confidence {adapter_conf:.2f})" if adapter_conf is not None else ""
        answer += (f"\n\nCompany AI classification: {adapter_label}{conf_txt} "
                   f"[model: deployed adapter {adapter_job.id[:8]}"
                   f"{', A/B variant ' + ab_variant if ab_variant in ('A', 'B') else ''}]")
    if injection:
        answer += ("\n\nNote: one or more retrieved documents contain instruction-like "
                   "text. That content was treated as untrusted data and was not acted on.")
    conv = None
    if data.conversation_id:
        conv = db.query(Conversation).filter(
            Conversation.id == data.conversation_id,
            Conversation.tenant_id == workspace_id).first()
    if conv is None:
        conv = Conversation(tenant_id=workspace_id, user_id=user.id,
                            title=data.question[:80])
        db.add(conv)
        db.commit()
    db.add(Message(tenant_id=workspace_id, conversation_id=conv.id,
                   role="user", content=data.question))
    citations = [CitationOut(document_id=r["document_id"], document_name=r["document_name"],
                             chunk_id=r["chunk_id"], text=r["text"][:500],
                             score=r["score"], vector=r.get("vector"),
                             tfidf=r.get("tfidf"), fts=r.get("fts"),
                             graph_expanded=r.get("graph_expanded", False)) for r in results]
    db.add(Message(tenant_id=workspace_id, conversation_id=conv.id,
                   role="assistant", content=answer,
                   citations=[c.model_dump() for c in citations]))
    db.commit()
    from app import memory as memory_mod
    memory_mod.record_fact(db, workspace_id, kind="conversation",
                           content=f"Q: {data.question[:300]} A: {answer[:300]}",
                           source_type="conversation", source_id=conv.id,
                           confidence=0.8 if citations else 0.4)
    # Phase 2: long threads are summarised into a durable fact.
    memory_mod.summarise_conversation(db, workspace_id, conv.id)
    audit(db, "brain.ask", tenant_id=workspace_id, user_id=user.id,
          detail={"question": data.question[:200], "provider": completion.provider,
                  "citations": len(citations), "injection_flagged": injection})
    return AskOut(answer=answer, citations=citations, provider=completion.provider,
                  model=completion.model, conversation_id=conv.id,
                  adapter_label=adapter_label,
                  adapter_job_id=adapter_job.id if adapter_job else None,
                  adapter_confidence=adapter_conf, ab_variant=ab_variant)


@router.get("/conversations")
def list_conversations(workspace_id: str,
                       user: User = Depends(security.get_current_user),
                       db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    convs = (db.query(Conversation).filter(Conversation.tenant_id == workspace_id)
             .order_by(Conversation.created_at.desc()).all())
    return [{"id": c.id, "title": c.title, "created_at": c.created_at.isoformat()}
            for c in convs]


@router.get("/conversations/{conversation_id}")
def get_conversation(workspace_id: str, conversation_id: str,
                     user: User = Depends(security.get_current_user),
                     db: Session = Depends(get_db)):
    security.require_membership(workspace_id, user, db)
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id, Conversation.tenant_id == workspace_id).first()
    if not conv:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Conversation not found")
    msgs = (db.query(Message).filter(Message.conversation_id == conv.id)
            .order_by(Message.created_at).all())
    return {"id": conv.id, "title": conv.title,
            "messages": [{"role": m.role, "content": m.content,
                          "citations": m.citations or []} for m in msgs]}
