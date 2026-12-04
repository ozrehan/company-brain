"""Persistent memory (Phase 2): facts, entities and relationships stored in
the DB with provenance (source doc/chunk, timestamp, tenant, confidence),
temporal validity, conflict flagging, conversation summarisation and
workflow memory. Nothing here is in-memory-only; a restart loses nothing.

Entity extraction is regex/NER-lite (spaCy is not installable on this VM —
see embeddings.py note). Its limits are documented: it finds the patterns
below reliably, but it will miss entities phrased in ways not covered and
can produce false positives on capitalised sentence starts. Confidence
reflects that (pattern matches 0.8-0.9, capitalised-phrase guesses 0.5).
"""
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import (Chunk, Conversation, Document, Entity, MemoryConflict,
                        MemoryFact, Message, Relationship)

_CAP = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b")
_STOP = {"The", "This", "That", "Acme Corp", "Monday", "Tuesday", "Wednesday",
         "Thursday", "Friday", "January", "February", "March", "April", "May",
         "June", "July", "August", "September", "October", "November", "December"}
_DEPTS = {"Engineering", "Sales", "Support", "Finance"}
# (metric topic, regex with one numeric group) — used for conflict detection.
_METRICS = [
    ("retention rate", re.compile(r"retention rate[^0-9]{0,40}?(\d+(?:\.\d+)?)\s*%")),
    ("churn", re.compile(r"churn[^0-9]{0,40}?(\d+(?:\.\d+)?)\s*%")),
    ("price", re.compile(r"price[^$0-9]{0,40}?\$(\d+(?:\.\d+)?)")),
    ("response time", re.compile(r"response time[^0-9]{0,40}?(\d+(?:\.\d+)?)\s*hours?")),
]


def record_fact(db: Session, tenant_id: str, kind: str, content: str,
                source_type: str | None = None, source_id: str | None = None,
                source_name: str | None = None, confidence: float | None = None,
                valid_from=None, valid_to=None) -> MemoryFact:
    fact = MemoryFact(tenant_id=tenant_id, kind=kind, content=content,
                      source_type=source_type, source_id=source_id,
                      source_name=source_name, confidence=confidence,
                      valid_from=valid_from, valid_to=valid_to)
    db.add(fact)
    db.commit()
    return fact


def supersede_fact(db: Session, old: MemoryFact, new_id: str) -> MemoryFact:
    """Temporal memory: the old fact is NOT deleted or overwritten — it is
    marked superseded with a valid_to timestamp, and the new fact points back."""
    old.superseded_by = new_id
    old.valid_to = datetime.now(timezone.utc)
    db.commit()
    return old


def search_facts(db: Session, tenant_id: str, query: str, limit: int = 20) -> list[MemoryFact]:
    """Memory search combining keyword overlap + vector cosine over fact
    contents + graph neighbours of entities named in the query."""
    facts = (db.query(MemoryFact).filter(MemoryFact.tenant_id == tenant_id)
             .order_by(MemoryFact.created_at.desc()).limit(200).all())
    if not facts:
        return []
    q = query.lower()
    q_words = {w for w in re.findall(r"[a-z0-9]+", q) if len(w) > 2}
    # Vector similarity (hashed embedding unless MiniLM is available).
    vec_scores: dict[str, float] = {}
    try:
        from app import embeddings as emb
        qvec, _ = emb.embed_texts([query])
        import numpy as np
        qv = np.asarray(qvec[0])
        for f in facts:
            fv, _ = emb.embed_texts([f.content])
            vec_scores[f.id] = float(np.dot(qv, np.asarray(fv[0])))
    except Exception:
        vec_scores = {}
    # Graph: entities named in the query -> their neighbours count as context.
    graph_boost: dict[str, float] = {}
    for ent in db.query(Entity).filter(Entity.tenant_id == tenant_id).all():
        if ent.name.lower() in q:
            for nb in neighbours(db, tenant_id, ent.name)["neighbours"]:
                graph_boost[nb["name"].lower()] = 0.3
    scored = []
    for f in facts:
        words = set(re.findall(r"[a-z0-9]+", f.content.lower()))
        kw = len(q_words & words) / max(len(q_words), 1) if q_words else 0
        vec = max(vec_scores.get(f.id, 0.0), 0.0)
        boost = max((graph_boost.get(w, 0.0) for w in words), default=0.0)
        scored.append((0.5 * kw + 0.4 * vec + boost, f))
    scored.sort(key=lambda t: -t[0])
    if not q.strip():
        return facts[:limit]
    return [f for s, f in scored if s > 0][:limit]


# ---- Knowledge graph ------------------------------------------------------

def _add_entity(db, tenant_id, name, etype, doc, chunk_id, confidence, existing):
    key = (name, etype)
    if key in existing:
        return existing[key]
    ent = Entity(tenant_id=tenant_id, name=name, entity_type=etype,
                 source_document_id=doc.id if doc else None,
                 chunk_id=chunk_id, confidence=confidence)
    db.add(ent)
    db.flush()
    existing[key] = ent
    return ent


def _add_rel(db, tenant_id, subj, relation, obj, doc, chunk_id, confidence, seen):
    key = (subj.id, relation, obj.id)
    if key in seen:
        return
    seen.add(key)
    db.add(Relationship(tenant_id=tenant_id, subject_id=subj.id, relation=relation,
                        object_id=obj.id,
                        source_document_id=doc.id if doc else None,
                        chunk_id=chunk_id, confidence=confidence))


def extract_entities(db: Session, tenant_id: str, document: Document) -> list[Entity]:
    """Extract entities + relations from a document. Idempotent per document
    (re-running it adds nothing new). Returns entities created in this call."""
    existing = {(e.name, e.entity_type): e for e in db.query(Entity).filter(
        Entity.tenant_id == tenant_id, Entity.source_document_id == document.id).all()}
    rel_seen = {(r.subject_id, r.relation, r.object_id) for r in db.query(Relationship).filter(
        Relationship.tenant_id == tenant_id,
        Relationship.source_document_id == document.id).all()}
    chunks = db.query(Chunk).filter(Chunk.document_id == document.id).all()
    created: list[Entity] = []

    def _new(name, etype, chunk_id, conf):
        before = len(existing)
        ent = _add_entity(db, tenant_id, name, etype, document, chunk_id, conf, existing)
        if len(existing) > before:
            created.append(ent)
        return ent

    for chunk in chunks:
        text = chunk.text
        heads: dict[str, str] = {}
        for m in re.finditer(r"Head of (\w+) is ([A-Z][a-z]+ [A-Z][a-z]+)", text):
            heads[m.group(2)] = m.group(1)
        for m in re.finditer(r"([A-Z][a-z]+ [A-Z][a-z]+) is (?:the )?Head of (\w+)", text):
            heads[m.group(1)] = m.group(2)
        for m in re.finditer(r"From:\s*([A-Z][a-z]+ [A-Z][a-z]+),\s*Head of (\w+)", text):
            heads[m.group(1)] = m.group(2)
        for person, dept in heads.items():
            p = _new(person, "person", chunk.id, 0.9)
            d = _new(dept, "department", chunk.id, 0.9)
            _add_rel(db, tenant_id, p, "leads", d, document, chunk.id, 0.9, rel_seen)
            _add_rel(db, tenant_id, p, "works_on", d, document, chunk.id, 0.8, rel_seen)
        for m in re.finditer(r"\b(Acme [A-Z][a-zA-Z]+)\b", text):
            _new(m.group(1), "product", chunk.id, 0.85)
        for m in re.finditer(r"\$(\d[\d,]*(?:\.\d+)?(?: per month)?)", text):
            _new(f"${m.group(1)}", "money", chunk.id, 0.9)
        for m in re.finditer(r"\b(Q[1-4])\b", text):
            _new(m.group(1), "date", chunk.id, 0.9)
        for phrase in ("security training", "Expense claims", "Remote work"):
            if phrase.lower() in text.lower():
                _new(phrase, "policy", chunk.id, 0.8)
        for m in _CAP.finditer(text):
            name = m.group(1)
            if name in _STOP or len(name) <= 2:
                continue
            if " " not in name and name not in _DEPTS and name not in heads:
                continue
            etype = "person" if name in heads else (
                "department" if name in _DEPTS else "thing")
            _new(name, etype, chunk.id, 0.6 if etype == "person" else 0.5)
        # Co-occurrence in this chunk -> MENTIONS edges (capped, low confidence).
        present = [e for e in db.query(Entity).filter(
            Entity.tenant_id == tenant_id).all() if e.name in text]
        for a, b in zip(present, present[1:5]):
            if a.id != b.id:
                _add_rel(db, tenant_id, a, "mentions", b, document, chunk.id, 0.4, rel_seen)
    db.commit()
    return created


def graph_for_workspace(db: Session, tenant_id: str) -> dict:
    ents = db.query(Entity).filter(Entity.tenant_id == tenant_id).all()
    rels = db.query(Relationship).filter(Relationship.tenant_id == tenant_id).all()
    by_id = {e.id: e for e in ents}
    return {
        "entities": [{"id": e.id, "name": e.name, "type": e.entity_type,
                      "confidence": e.confidence,
                      "source_document_id": e.source_document_id} for e in ents],
        "relationships": [{"subject": by_id[r.subject_id].name if r.subject_id in by_id else "?",
                           "relation": r.relation,
                           "object": by_id[r.object_id].name if r.object_id in by_id else "?",
                           "confidence": r.confidence} for r in rels],
    }


def neighbours(db: Session, tenant_id: str, name: str) -> dict:
    ent = db.query(Entity).filter(Entity.tenant_id == tenant_id,
                                  Entity.name.ilike(name)).first()
    if not ent:
        return {"entity": None, "neighbours": [], "evidence": []}
    rels = db.query(Relationship).filter(
        Relationship.tenant_id == tenant_id).all()
    by_id = {e.id: e for e in db.query(Entity).filter(Entity.tenant_id == tenant_id).all()}
    out, evidence = [], []
    seen_nb = set()
    for r in rels:
        other = None
        if r.subject_id == ent.id:
            other, direction = by_id.get(r.object_id), "out"
        elif r.object_id == ent.id:
            other, direction = by_id.get(r.subject_id), "in"
        if other and (other.name, r.relation, direction) not in seen_nb:
            seen_nb.add((other.name, r.relation, direction))
            out.append({"name": other.name, "type": other.entity_type,
                        "relation": r.relation, "direction": direction,
                        "confidence": r.confidence})
            if r.chunk_id:
                ch = db.query(Chunk).filter(Chunk.id == r.chunk_id).first()
                if ch and ch.id not in {e["chunk_id"] for e in evidence}:
                    evidence.append({"chunk_id": ch.id, "text": ch.text[:400],
                                     "document_id": ch.document_id})
    return {"entity": {"id": ent.id, "name": ent.name, "type": ent.entity_type},
            "neighbours": out, "evidence": evidence}


def graph_expansion_chunks(db: Session, tenant_id: str, base_results: list[dict],
                           limit: int = 2) -> list[dict]:
    """Chunks about graph neighbours of entities in the retrieved chunks."""
    names = set()
    for r in base_results:
        for ent in db.query(Entity).filter(Entity.tenant_id == tenant_id).all():
            if ent.name in r["text"]:
                names.add(ent.name)
    neighbour_names = set()
    for name in names:
        for nb in neighbours(db, tenant_id, name)["neighbours"]:
            neighbour_names.add(nb["name"])
    neighbour_names -= names
    if not neighbour_names:
        return []
    base_ids = {r["chunk_id"] for r in base_results}
    extra = []
    for chunk in db.query(Chunk).filter(Chunk.tenant_id == tenant_id).all():
        if chunk.id in base_ids:
            continue
        hit = [n for n in neighbour_names if n in chunk.text]
        if hit:
            doc = db.query(Document).filter(Document.id == chunk.document_id).first()
            extra.append({"chunk_id": chunk.id, "document_id": chunk.document_id,
                          "document_name": doc.filename if doc else "unknown",
                          "text": chunk.text, "score": 0.1,
                          "vector": 0.0, "tfidf": 0.0, "fts": 0.0,
                          "graph_expanded": True,
                          "graph_via": hit[0]})
        if len(extra) >= limit:
            break
    return extra


# ---- Conflicts (temporal / contradictory memory) --------------------------

def detect_conflicts_for_document(db: Session, tenant_id: str,
                                  document: Document) -> list[MemoryConflict]:
    """Compare numeric metric statements in a new document against chunks
    from other documents in the same tenant. Different values for the same
    metric -> a MemoryConflict row + a flagged memory fact. Both values are
    surfaced; nothing is overwritten."""
    new_chunks = db.query(Chunk).filter(Chunk.document_id == document.id).all()
    others = (db.query(Chunk).join(Document, Chunk.document_id == Document.id)
              .filter(Chunk.tenant_id == tenant_id,
                      Chunk.document_id != document.id).all())
    created = []
    for chunk in new_chunks:
        for topic, pat in _METRICS:
            m = pat.search(chunk.text)
            if not m:
                continue
            new_val = m.group(1)
            for other in others:
                om = pat.search(other.text)
                if om and om.group(1) != new_val:
                    other_doc = db.query(Document).filter(
                        Document.id == other.document_id).first()
                    dup = db.query(MemoryConflict).filter(
                        MemoryConflict.tenant_id == tenant_id,
                        MemoryConflict.topic == topic,
                        MemoryConflict.source_a == (other_doc.filename if other_doc else "?"),
                        MemoryConflict.source_b == document.filename).first()
                    if dup:
                        continue
                    detail = (f"Conflicting {topic}: "
                              f"{other_doc.filename if other_doc else '?'} says {om.group(1)}, "
                              f"but {document.filename} says {new_val}. Both are kept; "
                              f"a human should decide which is current.")
                    conf = MemoryConflict(
                        tenant_id=tenant_id, topic=topic, detail=detail,
                        fact_a_id=other.id, fact_b_id=chunk.id,
                        source_a=other_doc.filename if other_doc else "?",
                        source_b=document.filename)
                    db.add(conf)
                    db.commit()
                    record_fact(db, tenant_id, kind="conflict", content=detail,
                                source_type="document", source_id=document.id,
                                source_name=document.filename, confidence=0.9)
                    # Flag the conflicting fact row itself.
                    conf_fact = db.query(MemoryFact).filter(
                        MemoryFact.tenant_id == tenant_id,
                        MemoryFact.content == detail).first()
                    if conf_fact:
                        conf_fact.conflict_flag = True
                        db.commit()
                    created.append(conf)
    return created


def list_conflicts(db: Session, tenant_id: str) -> list[MemoryConflict]:
    return (db.query(MemoryConflict).filter(MemoryConflict.tenant_id == tenant_id)
            .order_by(MemoryConflict.created_at.desc()).all())


# ---- Conversation + workflow memory ---------------------------------------

def summarise_conversation(db: Session, tenant_id: str,
                           conversation_id: str) -> MemoryFact | None:
    """Summarise a long thread into one durable fact (source message ids
    kept in the content so the summary is traceable). Only runs once the
    thread has 6+ messages."""
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id, Conversation.tenant_id == tenant_id).first()
    if not conv:
        return None
    msgs = (db.query(Message).filter(Message.conversation_id == conv.id)
            .order_by(Message.created_at).all())
    if len(msgs) < 6:
        return None
    existing = db.query(MemoryFact).filter(
        MemoryFact.tenant_id == tenant_id, MemoryFact.kind == "conversation",
        MemoryFact.source_id == conv.id,
        MemoryFact.content.like("Conversation summary%")).first()
    if existing:
        return existing
    lines = []
    for m in msgs:
        first = m.content.split(". ")[0][:160]
        lines.append(f"{m.role}: {first}")
    ids = ", ".join(m.id[:8] for m in msgs)
    return record_fact(
        db, tenant_id, kind="conversation",
        content=f"Conversation summary ({conv.title or conv.id}): "
                + " | ".join(lines) + f" [messages: {ids}]",
        source_type="conversation", source_id=conv.id,
        source_name=conv.title, confidence=0.7)


def find_similar_workflows(db: Session, tenant_id: str, objective: str,
                           limit: int = 3) -> list[MemoryFact]:
    """Past workflow outcomes whose objective shares keywords with the new
    one. The orchestrator consults this before planning."""
    words = {w for w in re.findall(r"[a-z0-9]+", objective.lower()) if len(w) > 3}
    facts = (db.query(MemoryFact).filter(MemoryFact.tenant_id == tenant_id,
                                         MemoryFact.kind == "workflow").all())
    scored = []
    for f in facts:
        fw = set(re.findall(r"[a-z0-9]+", f.content.lower()))
        overlap = len(words & fw)
        if overlap:
            scored.append((overlap, f))
    scored.sort(key=lambda t: -t[0])
    return [f for _, f in scored[:limit]]
